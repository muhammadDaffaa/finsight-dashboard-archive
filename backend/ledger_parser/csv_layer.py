"""Read-only canonical CSV adapters used by the unified API data hub."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import date as Date
from datetime import datetime
from datetime import time as Time
from pathlib import Path
from threading import RLock
from typing import Literal, TypeVar

import yaml
from pydantic import BaseModel, ConfigDict, Field

from ledger_parser.models import ValidationIssue

Flow = Literal[
    "income", "expense", "transfer", "saving", "debt_payment", "adjustment",
    "uncategorized", "unclassified", "allocation",
]
AccountType = Literal["bank", "kantong", "e-wallet", "kartu_kredit", "pinjaman"]
Role = Literal["balance", "remaining_limit", "debt"]
CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
LEDGER_HEADERS = ("date", "description", "category", "subcategory", "account", "incoming", "outgoing")
MASTER_HEADERS = ("account", "balance", "updated", "notes")
HEADER_ALIASES = {
    "tanggal": "date", "date": "date", "datetime": "date",
    "keterangan": "description", "deskripsi": "description", "description": "description",
    "kategori": "category", "category": "category",
    "subkategori": "subcategory", "sub_kategori": "subcategory", "subcategory": "subcategory",
    "akun": "account", "account": "account", "account_id": "account",
    "masuk": "incoming", "income": "incoming", "incoming": "incoming",
    "keluar": "outgoing", "expense": "outgoing", "outgoing": "outgoing",
    "saldo": "balance", "balance": "balance",
    "terakhir_update": "updated", "updated_at": "updated", "updated": "updated",
    "notes": "notes", "catatan": "notes",
}


class CSVSourceError(ValueError):
    """Redacted error: source values must never enter logs."""


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AccountRule(FrozenModel):
    type: AccountType
    include_net_worth: bool
    role: Role
    review_required: bool = False


class AccountsConfig(FrozenModel):
    schema_version: Literal[1]
    accounts: dict[str, AccountRule]
    aliases: dict[str, str] = Field(default_factory=dict)


class CategoryConfig(FrozenModel):
    schema_version: Literal[1]
    categories: dict[str, Flow]
    aliases: dict[str, str] = Field(default_factory=dict)
    payment_methods: dict[str, Literal["cash"]] = Field(default_factory=dict)
    direction_categories: dict[str, str] = Field(default_factory=dict)


class CSVAccount(FrozenModel):
    account_id: str
    account_type: AccountType | None
    updated: Date
    balance: int | None = Field(repr=False)
    remaining_limit: int | None = Field(default=None, repr=False)
    debt: int | None = Field(default=None, repr=False)
    include_net_worth: bool
    net_worth_contribution: int = Field(repr=False)


class CSVTransaction(FrozenModel):
    transaction_id: str
    data_row: int
    date: Date
    time: Time | None = None
    description: str = Field(repr=False)
    source_account: str = Field(repr=False)
    account_id: str
    category: str
    subcategory: str = Field(repr=False)
    flow: Flow
    payment_method: Literal["cash"] | None = None
    incoming: int = Field(repr=False)
    outgoing: int = Field(repr=False)

    @property
    def exclude_from_cash_flow(self) -> bool:
        return self.flow in {"adjustment", "transfer"}

    @property
    def exclude_from_savings_rate(self) -> bool:
        return self.flow == "adjustment"


class CSVIssue(FrozenModel):
    file_path: str
    line: int | None
    entity: str
    issue: str
    raw: None = None


class CSVSnapshot(FrozenModel):
    accounts: tuple[CSVAccount, ...]
    transactions: tuple[CSVTransaction, ...]
    issues: tuple[CSVIssue, ...]


def account_key(label: str) -> str:
    return hashlib.sha256(label.strip().casefold().encode("utf-8")).hexdigest()


def _issue(issues: list[ValidationIssue], path: Path, row: int | None, entity: str, message: str) -> None:
    issues.append(ValidationIssue(file_path=str(path), line=row, entity=entity, issue=message))


def _integer(value: str, path: Path, row: int) -> int:
    if not re.fullmatch(r"[+-]?\d+", value.strip()):
        raise CSVSourceError(f"{path.name}: data row {row}: invalid integer")
    return int(value)


def _rows(path: Path, expected: tuple[str, ...]) -> tuple[tuple[str, ...], list[list[str]]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            raw_header = next(reader, None)
            if raw_header is None:
                raise CSVSourceError(f"{path.name}: missing header")
            header = tuple(HEADER_ALIASES.get(h.strip().casefold().replace(" ", "_"), "") for h in raw_header)
            if expected == MASTER_HEADERS:
                header = tuple("notes" if h == "description" else h for h in header)
            if len(header) != len(expected) or set(header) != set(expected):
                raise CSVSourceError(f"{path.name}: invalid or duplicate header")
            return header, list(reader)
    except (OSError, UnicodeError, csv.Error):
        raise CSVSourceError(f"{path.name}: cannot read CSV") from None


def parse_accounts(
    path: Path, config: AccountsConfig, issues: list[ValidationIssue],
) -> tuple[CSVAccount, ...]:
    header, rows = _rows(path, MASTER_HEADERS)
    result: list[CSVAccount] = []
    seen: set[str] = set()
    for number, row in enumerate(rows, 1):
        if len(row) != len(header):
            raise CSVSourceError(f"{path.name}: data row {number}: invalid field count")
        cells = dict(zip(header, row))
        if not cells["account"].strip():
            raise CSVSourceError(f"{path.name}: data row {number}: empty account")
        key = account_key(cells["account"])
        if key in seen:
            raise CSVSourceError(f"{path.name}: data row {number}: duplicate account")
        seen.add(key)
        amount = _integer(cells["balance"], path, number)
        try:
            updated = Date.fromisoformat(cells["updated"])
        except ValueError:
            raise CSVSourceError(f"{path.name}: data row {number}: invalid update date") from None
        rule = config.accounts.get(key)
        if rule is None:
            _issue(issues, path, number, "account", "unclassified_account")
        if rule is not None and rule.review_required:
            _issue(issues, path, number, "account", "account_reconciliation_required")
        role = rule.role if rule else None
        include = bool(rule and rule.include_net_worth and role != "remaining_limit")
        if rule and role == "remaining_limit" and rule.include_net_worth:
            _issue(issues, path, number, "account", "remaining_limit_excluded_from_net_worth")
        result.append(CSVAccount(
            account_id=key, account_type=rule.type if rule else None,
            updated=updated, balance=amount if role == "balance" else None,
            debt=abs(amount) if role == "debt" else None,
            remaining_limit=amount if role == "remaining_limit" else None,
            include_net_worth=include,
            net_worth_contribution=(-abs(amount) if role == "debt" else amount) if include else 0,
        ))
    return tuple(result)


def parse_ledger(
    path: Path, accounts: tuple[CSVAccount, ...], account_config: AccountsConfig,
    category_config: CategoryConfig, issues: list[ValidationIssue],
) -> tuple[CSVTransaction, ...]:
    header, rows = _rows(path, LEDGER_HEADERS)
    registry = {account.account_id for account in accounts}
    for target in account_config.aliases.values():
        if target not in registry:
            raise CSVSourceError("accounts configuration: alias target absent from master")
    for target in category_config.aliases.values():
        if target not in category_config.categories:
            raise CSVSourceError("category configuration: alias target absent")
    counts: Counter[str] = Counter()
    result: list[CSVTransaction] = []
    for number, row in enumerate(rows, 1):
        if len(row) > len(header) and header == LEDGER_HEADERS:
            row = [row[0], ",".join(row[1:-5]), *row[-5:]]
            _issue(issues, path, number, "transaction", "extra_columns_repaired")
        if len(row) != len(header):
            raise CSVSourceError(f"{path.name}: data row {number}: invalid field count")
        cells = dict(zip(header, row))
        try:
            stamp = datetime.fromisoformat(cells["date"].strip())
        except ValueError:
            raise CSVSourceError(f"{path.name}: data row {number}: invalid date") from None
        has_time = bool(re.search(r"[T ]\d{2}:", cells["date"].strip()))
        incoming = _integer(cells["incoming"], path, number)
        outgoing = _integer(cells["outgoing"], path, number)
        if incoming == outgoing == 0:
            _issue(issues, path, number, "transaction", "zero_amount")
        identity = json.dumps([
            stamp.isoformat(), cells["description"], cells["account"], incoming, outgoing,
        ], ensure_ascii=True, separators=(",", ":"))
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        counts[digest] += 1
        source_key = account_key(cells["account"])
        key = source_key if source_key in registry else account_config.aliases.get(source_key, "unassigned")
        if key == "unassigned":
            _issue(issues, path, number, "transaction", "unknown_account_unassigned")
        category = cells["category"].strip()
        category = category_config.aliases.get(category, category)
        flow: Flow = category_config.categories.get(category, "unclassified")
        payment_method = category_config.payment_methods.get(category)
        if payment_method is not None or category in category_config.direction_categories:
            category = category_config.direction_categories.get(category, "Tanpa kategori")
            _issue(issues, path, number, "transaction",
                   "payment_method_without_category" if payment_method else "direction_without_category")
            if incoming > 0 and outgoing == 0:
                flow = "income"
            elif outgoing > 0 and incoming == 0:
                flow = "expense"
            else:
                flow = "unclassified"
                _issue(issues, path, number, "transaction", "ambiguous_payment_direction")
        if flow == "unclassified":
            _issue(issues, path, number, "transaction", "unclassified_category")
        result.append(CSVTransaction(
            transaction_id=f"{digest}-{counts[digest]}", data_row=number,
            date=stamp.date(), time=stamp.timetz() if has_time else None,
            description=cells["description"], source_account=cells["account"],
            account_id=key, category=category, subcategory=cells["subcategory"],
            flow=flow, payment_method=payment_method, incoming=incoming, outgoing=outgoing,
        ))
    return tuple(result)


ConfigT = TypeVar("ConfigT", AccountsConfig, CategoryConfig)


def _load_config(path: Path, model: type[ConfigT]) -> ConfigT:
    try:
        with path.open(encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
        return model.model_validate(data)
    except (OSError, UnicodeError, yaml.YAMLError, ValueError):
        raise CSVSourceError(f"{path.name}: invalid or missing configuration") from None


class CSVDataSource:
    """One cache per source; construction and reads never modify the vault."""

    def __init__(self, vault_root: Path, config_dir: Path = CONFIG_DIR) -> None:
        self.ledger_path = vault_root / "transactions" / "master_ledger.csv"
        self.master_path = vault_root / "assets" / "master_accounts.csv"
        self.accounts_path = config_dir / "accounts.yaml"
        self.categories_path = config_dir / "category_map.yaml"
        self._lock = RLock()
        self._signature: tuple[tuple[int, int], ...] | None = None
        self._snapshot: CSVSnapshot | None = None

    def _stat(self) -> tuple[tuple[int, int], ...]:
        try:
            return tuple((s.st_mtime_ns, s.st_size) for s in (
                path.stat() for path in (
                    self.ledger_path, self.master_path, self.accounts_path, self.categories_path,
                )
            ))
        except OSError:
            raise CSVSourceError("CSV source or configuration unavailable") from None

    def read(self) -> CSVSnapshot:
        with self._lock:
            signature = self._stat()
            if self._snapshot is not None and signature == self._signature:
                return self._snapshot
            account_config = _load_config(self.accounts_path, AccountsConfig)
            category_config = _load_config(self.categories_path, CategoryConfig)
            issues: list[ValidationIssue] = []
            accounts = parse_accounts(self.master_path, account_config, issues)
            transactions = parse_ledger(self.ledger_path, accounts, account_config, category_config, issues)
            if signature != self._stat():
                raise CSVSourceError("CSV source changed during parse; retry")
            snapshot = CSVSnapshot(
                accounts=accounts, transactions=transactions,
                issues=tuple(CSVIssue(**issue.model_dump()) for issue in issues),
            )
            self._signature, self._snapshot = signature, snapshot
            return snapshot
