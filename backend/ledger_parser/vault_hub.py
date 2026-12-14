"""Dynamic read-only vault registry, coherent snapshots and redacted stale fallback."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any

import yaml

from ledger_parser import parsers
from ledger_parser.csv_layer import (
    CONFIG_DIR,
    AccountsConfig,
    CategoryConfig,
    CSVIssue,
    CSVSnapshot,
    CSVSourceError,
    parse_accounts,
    parse_ledger,
)
from ledger_parser.models import ValidationIssue

log = logging.getLogger("finsight.sources")
SCHEMA_VERSION = "4"
Stamp = tuple[int, int, int]  # mtime_ns, size, inode (atomic-save detection)


class SourceUnavailable(ValueError):
    pass


@dataclass(frozen=True)
class VaultSnapshot:
    csv: CSVSnapshot
    datasets: tuple[dict[str, Any], ...]
    supplemental: dict[str, Any]
    sources: tuple[dict[str, Any], ...]
    issues: tuple[CSVIssue, ...]
    generated_at: str
    data_as_of: str
    version: str
    parse_ms: float
    stale: bool = False

    def meta(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION, "generated_at": self.generated_at,
            "data_as_of": self.data_as_of, "sources": list(self.sources),
            "issue_count": len(self.issues), "stale": self.stale,
        }


def _issue(name: str, kind: str, line: int | None = None) -> CSVIssue:
    return CSVIssue(file_path=name, line=line, entity="source", issue=kind)


def _key(day: str, description: str, value: int) -> tuple[str, str, int]:
    return day[:10], re.sub(r"\s+", " ", description).strip().casefold(), abs(value)


def _csv_dataset(name: str, raw: bytes, issues: list[CSVIssue]) -> dict[str, Any]:
    try:
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True))
    except (UnicodeError, csv.Error):
        raise SourceUnavailable("invalid_csv") from None
    if not rows:
        raise SourceUnavailable("missing_csv_header")
    header = rows[0]
    normalized = [value.strip().casefold() for value in header]
    actual = ["tanggal", "deskripsi", "jumlah", "kategori", "tipo"]
    daily = ["tanggal", "deskripsi", "kategori", "pos", "nominal", "alokasi", "type", "realisasi"]
    schema = "actual" if normalized == actual else "daily" if normalized == daily else "unknown"
    if schema == "unknown":
        issues.append(_issue(name, "unknown_csv_schema"))
    records: list[dict[str, Any]] = []
    for number, row in enumerate(rows[1:], 1):
        if len(row) != len(header):
            raise SourceUnavailable("invalid_csv_width")
        record: dict[str, Any] = dict(zip(header, row))
        if schema in {"actual", "daily"}:
            try:
                stamp = datetime.fromisoformat(row[0]).date().isoformat()
                amount_index = 2 if schema == "actual" else 4
                if not re.fullmatch(r"[+-]?\d+", row[amount_index].strip()):
                    raise ValueError
                amount = int(row[amount_index])
                if schema == "daily" and not re.fullmatch(r"[+-]?\d+", row[7].strip()):
                    raise ValueError
            except ValueError:
                raise SourceUnavailable("invalid_csv_value") from None
            record.update(date=stamp, description=row[1], amount=amount)
            if amount == 0:
                issues.append(_issue(name, "zero_amount", number))
        records.append(record)
    return {
        "name": name, "schema": schema, "header": header,
        "rows": records, "ledger_overlap_rows": 0,
    }


class VaultHub:
    """Stat/rediscover at most once per second; retry incomplete saves after 300ms."""

    def __init__(self, vault_root: Path, config_dir: Path = CONFIG_DIR) -> None:
        self.root, self.config_dir = vault_root, config_dir
        self.started = time.monotonic()
        self._checked = float("-inf")
        self._signature: dict[str, Stamp] = {}
        self._snapshot: VaultSnapshot | None = None
        self._response: VaultSnapshot | None = None
        self._last_good_signature: dict[str, Stamp] = {}
        self._lock = RLock()
        self.last_parse_ms = 0.0
        self.build_count = 0
        self._failed_refresh = False

    def discover(self) -> dict[str, Path]:
        if not self.root.is_dir():
            raise SourceUnavailable("vault_unavailable")
        sources = {
            "transactions/master_ledger.csv": self.root / "transactions/master_ledger.csv",
            "assets/master_accounts.csv": self.root / "assets/master_accounts.csv",
            "@config/accounts.yaml": self.config_dir / "accounts.yaml",
            "@config/category_map.yaml": self.config_dir / "category_map.yaml",
        }
        patterns = (
            "budgets/actuals/*.csv", "daily/**/*.csv",
            "budgets/periods/*.md", "budgets/actuals/*.md", "assets/investment/**/*.md",
        )
        for pattern in patterns:
            for path in self.root.glob(pattern):
                if path.is_file():
                    sources[str(path.relative_to(self.root))] = path
        for name in (
            "budgets/master-budget.md", "budgets/planned-expenses.json",
            "assets/savings.md", "liabilities/hutang.md", "receivables/receivables.md",
        ):
            path = self.root / name
            if path.exists():
                sources[name] = path
        return dict(sorted(sources.items()))

    @staticmethod
    def _stat(sources: dict[str, Path]) -> dict[str, Stamp]:
        result = {}
        for name, path in sources.items():
            try:
                stat = path.stat()
            except OSError:
                raise SourceUnavailable("source_missing") from None
            result[name] = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
        return result

    def _stale(self, kind: str) -> VaultSnapshot:
        log.warning("source_refresh_failed count=1")
        if self._snapshot is None:
            raise SourceUnavailable(kind)
        original = self._snapshot
        # _snapshot stores the last valid result, never accumulated transient issues.
        return replace(original, stale=True, issues=(*original.issues, _issue(str(self.root), kind)))

    def get(self) -> VaultSnapshot:
        with self._lock:
            now = time.monotonic()
            if now - self._checked < 1:
                if self._response is not None:
                    return self._response
                if self._failed_refresh:
                    raise SourceUnavailable("source_unavailable")
            self._checked = now
            began = time.perf_counter()
            try:
                sources = self.discover()
                signature = self._stat(sources)
                missing = self._last_good_signature.keys() - signature.keys()
                if missing:
                    raise SourceUnavailable("source_missing")
                replaced = any(
                    name in self._signature and stamp[2] != self._signature[name][2]
                    for name, stamp in signature.items()
                )
                previous = self._signature
                self._signature = signature
                if replaced and self._snapshot is not None and not self._failed_refresh:
                    raise SourceUnavailable("source_replaced")
                if self._snapshot is not None and signature == previous and signature == self._last_good_signature:
                    self._response = self._snapshot
                    return self._response
                # Debounce recent saves once, rather than persisting a partial-file issue.
                recent = any(time.time_ns() - stamp[0] < 1_000_000_000 for stamp in signature.values())
                if recent:
                    time.sleep(0.3)
                    sources = self.discover()
                    signature = self._stat(sources)
                snapshot: VaultSnapshot | None = None
                for attempt in range(2):
                    try:
                        blobs = {name: path.read_bytes() for name, path in sources.items()}
                        if self._last_good_signature.keys() - signature.keys():
                            raise SourceUnavailable("source_missing")
                        incomplete = any(
                            name.endswith(".csv") and blob and not blob.endswith((b"\n", b"\r"))
                            for name, blob in blobs.items()
                        )
                        if incomplete and attempt == 0 and not recent:
                            raise SourceUnavailable("incomplete_csv_write")
                        snapshot = self._build(sources, signature, blobs)
                        final_sources = self.discover()
                        if signature != self._stat(final_sources):
                            raise SourceUnavailable("source_changed_during_parse")
                        break
                    except (SourceUnavailable, CSVSourceError, ValueError, TypeError, KeyError,
                            OSError, UnicodeError, yaml.YAMLError):
                        if attempt == 1:
                            raise SourceUnavailable("source_parse_failed") from None
                        time.sleep(0.3)
                        sources = self.discover()
                        signature = self._stat(sources)
                assert snapshot is not None
                self.last_parse_ms = round((time.perf_counter() - began) * 1000, 3)
                self.build_count += 1
                self._snapshot = replace(snapshot, parse_ms=self.last_parse_ms)
                self._failed_refresh = False
                self._last_good_signature = self._signature = signature
                self._response = self._snapshot
                log.info("source_refresh sources=%d issues=%d duration_ms=%.3f",
                         len(sources), len(snapshot.issues), self.last_parse_ms)
            except SourceUnavailable as exc:
                self._failed_refresh = True
                self._response = self._stale(str(exc))
            except OSError:
                self._failed_refresh = True
                self._response = self._stale("source_unavailable")
            return self._response

    def _build(
        self, sources: dict[str, Path], signature: dict[str, Stamp], blobs: dict[str, bytes],
    ) -> VaultSnapshot:
        accounts_config = AccountsConfig.model_validate(
            yaml.safe_load(blobs["@config/accounts.yaml"].decode("utf-8"))
        )
        category_config = CategoryConfig.model_validate(
            yaml.safe_load(blobs["@config/category_map.yaml"].decode("utf-8"))
        )
        old_issues: list[ValidationIssue] = []
        accounts = parse_accounts(sources["assets/master_accounts.csv"], accounts_config, old_issues)
        transactions = parse_ledger(
            sources["transactions/master_ledger.csv"], accounts, accounts_config, category_config, old_issues,
        )
        issues = [CSVIssue(
            file_path=i.file_path, line=i.line, entity=i.entity,
            issue=i.issue, raw=None,
        ) for i in old_issues]
        datasets = []
        row_counts = {"assets/master_accounts.csv": len(accounts), "transactions/master_ledger.csv": len(transactions)}
        ledger_keys = Counter(_key(t.date.isoformat(), t.description, t.incoming-t.outgoing) for t in transactions)
        for name, blob in blobs.items():
            if name.endswith(".csv") and name not in row_counts:
                dataset = _csv_dataset(name, blob, issues)
                if dataset["schema"] == "daily":
                    keys = Counter(_key(r["date"], r["description"], r["amount"]) for r in dataset["rows"])
                    dataset["ledger_overlap_rows"] = sum((keys & ledger_keys).values())
                datasets.append(dataset)
                row_counts[name] = len(dataset["rows"])
            elif name.endswith(".json"):
                data = json.loads(blob)  # Reject a file mid-write before tolerant legacy parsing.
                row_counts[name] = len(data) if isinstance(data, list) else 0
            elif name.endswith(".md"):
                text = blob.decode("utf-8")
                if text.startswith("---"):
                    front = re.match(r"\A---\r?\n(.*?)\r?\n---", text, re.DOTALL)
                    if front is None:
                        raise SourceUnavailable("incomplete_frontmatter")
                    yaml.safe_load(front.group(1))
                row_counts[name] = len(parsers._parse_md_table(text))
        supplemental: dict[str, Any] = {}
        parser_issues: list[ValidationIssue] = []
        for name, function, present in (
            ("budgets", parsers.parse_budgets, any(n.startswith("budgets/periods/") for n in sources)),
            ("actuals", parsers.parse_actuals, any(n.startswith("budgets/actuals/") and n.endswith(".md") for n in sources)),
            ("liabilities", parsers.parse_liabilities, "liabilities/hutang.md" in sources),
            ("receivables", parsers.parse_receivables, "receivables/receivables.md" in sources),
            ("investments", parsers.parse_investments, any(n.startswith("assets/investment/") for n in sources)),
            ("planned_expenses", parsers.parse_planned_expenses, "budgets/planned-expenses.json" in sources),
        ):
            supplemental[name] = [r.model_dump() for r in function(self.root, parser_issues)] if present else []
        if "budgets/planned-expenses.json" in sources:
            row_counts["budgets/planned-expenses.json"] = len(supplemental["planned_expenses"])
        supplemental["assets"] = []
        supplemental["master_budget"] = []
        if "budgets/master-budget.md" in sources:
            master_budget = parsers.parse_master_budget(self.root, parser_issues)
            if master_budget is not None:
                supplemental["master_budget"] = [master_budget.model_dump()]
        if "assets/savings.md" in sources:
            assets = parsers.parse_assets(self.root, parser_issues)
            if assets:
                supplemental["assets"] = [assets.model_dump()]
        for item in parser_issues:
            issues.append(CSVIssue(
                file_path=item.file_path, line=item.line, entity=item.entity,
                issue="supplemental_validation", raw=None,
            ))
        for name in ("budgets/master-budget.md", "assets/savings.md", "liabilities/hutang.md"):
            if name not in sources:
                issues.append(_issue(name, "optional_source_missing"))
        summaries: list[dict[str, Any]] = []
        for name, stamp in signature.items():
            summaries.append({
                "name": name, "mtime": datetime.fromtimestamp(stamp[0]/1e9, UTC).isoformat(),
                "rows": row_counts.get(name, 0),
            })
        digest = hashlib.sha256()
        for name, blob in sorted(blobs.items()):
            digest.update(name.encode())
            digest.update(hashlib.sha256(blob).digest())
        now = datetime.now(UTC).isoformat()
        return VaultSnapshot(
            csv=CSVSnapshot(accounts=accounts, transactions=transactions, issues=tuple(issues)),
            datasets=tuple(datasets), supplemental=supplemental, sources=tuple(summaries),
            issues=tuple(issues), generated_at=now,
            data_as_of=max(s["mtime"] for s in summaries if not s["name"].startswith("@config/")),
            version=digest.hexdigest(), parse_ms=0,
        )
