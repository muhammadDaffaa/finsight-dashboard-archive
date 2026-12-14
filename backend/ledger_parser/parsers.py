"""Parsers for the Finsight Ledger Obsidian vault.

Each parser is a pure function taking a vault root Path and returning structured
records plus accumulated ValidationIssue entries. The vault is treated as
read-only; parsers only open files for reading.

Supported formats:
  - YAML event-type blocks inside ``##`` markdown files (liabilities, investments)
  - Markdown tables with ``|| col |`` pipes (budgets, savings, receivables)
  - CSV for actuals (budgets/actuals/*-budget.csv)
  - JSON for planned-expenses (budgets/planned-expenses.json)
  - Markdown tables for daily transactions (transactions/YYYY-MM-DD.md)
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ledger_parser.models import (
    ActualLine,
    ActualSummary,
    AssetRecord,
    AssetSummary,
    BudgetCategory,
    BudgetPeriod,
    BudgetSummary,
    DashboardSnapshot,
    EventRecord,
    InvestmentHolding,
    InvestmentSummary,
    InvestmentValuation,
    LiabilityRecord,
    ParseSummary,
    PlannedExpense,
    ReceivableRecord,
    TimelineEntry,
    TimelineResponse,
    TransactionRecord,
    ValidationIssue,
)

VAULT_PATH = Path("/home/raspi/Documents/Obsidian/Finsight")

KNOWN_SCHEMA_VERSIONS: set[str] = {"1", "1.0", "2"}

# Regexes
FRONTMATER_RE = re.compile(r"\A---\n(.*?)\n---\s*", re.DOTALL)
EVENT_BLOCK_RE = re.compile(r"^\s*-\s+({[^}]+(?:\{[^}]*\})*\})\s*$", re.MULTILINE)
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
AMOUNT_RE = re.compile(r"R?p?\s*([\d.,]+)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _read_file_safe(path: Path, issues: list[ValidationIssue]) -> str | None:
    try:
        return _read_text(path)
    except OSError as exc:
        issues.append(
            ValidationIssue(
                file_path=str(path),
                line=None,
                entity="file",
                issue=f"Cannot read file: {exc}",
                raw=None,
            )
        )
        return None


def _parse_idr_amount(text: str | None) -> int:
    """Parse 'Rp13.000.000' / '13,000,000' / '3.210.000' -> int.

    Handles Indonesian notation (dot thousands, comma decimal) and
    plain integer strings. Returns 0 for None/empty.
    """
    if not text:
        return 0
    s = text.strip()
    if not s:
        return 0
    # Remove currency symbols and spaces
    s = s.replace("Rp", "").replace("rp", "").strip()
    # Extract only the first numeric amount (handles "Rp2.910 (di Jago)" → "2.910")
    m = re.search(r"[\d.,]+", s)
    if m:
        s = m.group(0)
    else:
        return 0
    # Normalize: if there's a comma as decimal separator with <3 digits after,
    # Indonesian format (dot=thousand, comma=decimal). Otherwise dot=decimal.
    if "," in s and "." in s:
        if s.rindex(",") > s.rindex("."):  # comma after last dot => Indonesian
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # Could be decimal or thousands. If 3-digit group, thousands; else decimal.
        parts = s.split(",")
        if all(len(p) == 3 for p in parts[1:]):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    elif "." in s:
        # Indonesian format: dots are thousand separators
        # Pattern: segments after first all exactly 3 digits
        # (e.g. 13.000.000, 2.910, 121.980.000)
        parts = s.split(".")
        if len(parts) >= 2 and all(len(p) == 3 for p in parts[1:]):
            s = s.replace(".", "")
        # Also handle single segment after dot like "2.910" → 2910
        elif len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) < 4:
            s = s.replace(".", "")
    # Remove remaining non-numeric
    digits = re.sub(r"[^\d.]", "", s)
    try:
        return int(float(digits))
    except ValueError:
        return 0


def _parse_amount(value: Any) -> int:
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        return _parse_idr_amount(value)
    return 0


def _normalize_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    s = str(value).strip()
    m = DATE_RE.search(s)
    if m:
        return m.group(1)
    return None


def _extract_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    m = FRONTMATER_RE.search(text)
    if not m:
        return {}, text
    raw = m.group(1)
    body = text[m.end() :]
    try:
        data = yaml.safe_load(raw)
        if isinstance(data, dict):
            return data, body
    except yaml.YAMLError:
        return {}, body
    return {}, body


def _validate_schema_version(
    data: dict[str, Any], file_path: Path | str, issues: list[ValidationIssue]
) -> bool:
    """Return True if the file declares a schema_version we don't model.

    Tolerance: an unknown version does not stop parsing — recognised fields are
    still extracted and a ``ValidationIssue`` (warning) is appended so callers
    can surface an "unknown schema" banner in the UI.
    """
    sv = data.get("schema_version")
    if sv is None:
        return False
    sv_str = str(sv)
    if sv_str in KNOWN_SCHEMA_VERSIONS:
        return False
    issues.append(
        ValidationIssue(
            file_path=str(file_path),
            line=None,
            entity="file",
            issue=f"Unknown schema_version '{sv_str}' — parsing recognised fields only",
            raw=None,
        )
    )
    return True


def _find_yaml_blocks(text: str) -> list[dict[str, Any]]:
    """Find YAML dict blocks in ``- { ... }`` event style and standalone
    ``key: value`` blocks. Returns list of parsed dicts.
    """
    results: list[dict[str, Any]] = []
    # Event-style: lines like `- event_type: foo` followed by indented fields
    for match in re.finditer(
        r"^-\s*(\w+):\s*(\S*)\s*\n(?:(?:[ \t]+.*?\n)*)",
        text,
        re.MULTILINE,
    ):
        block = match.group(0)
        try:
            parsed = yaml.safe_load(block)
            if isinstance(parsed, dict):
                results.append(parsed)
            elif isinstance(parsed, list):
                for item in parsed:
                    if isinstance(item, dict) and "event_type" in item:
                        results.append(item)
        except yaml.YAMLError:
            continue
    # Also try inline `- {event_type: foo, amount: bar}` form
    for match in EVENT_BLOCK_RE.finditer(text):
        raw = match.group(1)
        try:
            parsed = yaml.safe_load(raw)
            if isinstance(parsed, dict) and "event_type" in parsed and parsed not in results:
                results.append(parsed)
        except yaml.YAMLError:
            continue
    return results


def _parse_event_records(
    text: str, file_path: Path, issues: list[ValidationIssue]
) -> list[EventRecord]:
    """Parse event-type YAML blocks from markdown file text."""
    blocks = _find_yaml_blocks(text)
    records: list[EventRecord] = []
    for block in blocks:
        if "event_type" not in block:
            continue
        known = {
            "event_type",
            "id",
            "date",
            "amount",
            "currency",
            "account",
            "counterparty",
            "category",
            "record_status",
            "notes",
            "tags",
            "created_at",
            "supersedes",
        }
        unknown = {k: v for k, v in block.items() if k not in known}
        try:
            rec = EventRecord(
                event_type=str(block["event_type"]),
                id=block.get("id"),
                date=_normalize_date(block.get("date")),
                amount=block.get("amount"),
                currency=block.get("currency", "IDR"),
                account=block.get("account"),
                counterparty=block.get("counterparty"),
                category=block.get("category"),
                record_status=str(block.get("record_status", "confirmed")),
                notes=block.get("notes"),
                tags=block.get("tags") or [],
                created_at=block.get("created_at"),
                sup=block.get("supersedes"),
                unknown=unknown,
            )
            records.append(rec)
        except ValidationError as exc:
            issues.append(
                ValidationIssue(
                    file_path=str(file_path),
                    line=None,
                    entity="event",
                    issue=str(exc),
                    raw=str(block),
                )
            )
    return records


def _parse_currency_amount(value: Any) -> str:
    """Extract currency code from a value or default to IDR."""
    if isinstance(value, str) and len(value) <= 3 and value.isalpha():
        return value.upper()
    if isinstance(value, (dict,)):
        return str(value.get("currency", "IDR")).upper()
    return "IDR"


# ---------------------------------------------------------------------------
# Markdown table helpers
# ---------------------------------------------------------------------------

MD_TABLE_ROW_RE = re.compile(r"^\|?\s*(.+?)\s*\|?$")


def _parse_md_table(text: str) -> list[list[str]]:
    """Parse markdown tables into rows of cell strings.

    Handles both ``|| col |`` (double-pipe Obsidian) and standard ``| col |``
    pipes. Returns data rows (header and separator excluded by caller logic).
    """
    rows: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # Obsidian-style with leading ||
        if stripped.startswith("||"):
            cells = _split_pipe_row(stripped)
            if cells and any(c.strip() for c in cells):
                rows.append(cells)
            continue
        # Standard markdown table row
        if stripped.startswith("|") and "---" not in stripped:
            cells = _split_pipe_row(stripped)
            if cells:
                rows.append(cells)
        # Also handle rows that contain pipes without leading |
        elif "|" in stripped and "---" not in stripped:
            cells = _split_pipe_row(stripped)
            if cells and len(cells) > 1:
                rows.append(cells)
    # Remove separator rows
    return [r for r in rows if not _is_separator_row(r)]


def _is_table_row(line: str) -> bool:
    return "|" in line and "---" not in line


def _is_separator(line: str) -> bool:
    return line.startswith(("---", "___"))


def _is_separator_row(cells: list[str]) -> bool:
    return any(c.strip().startswith("---") for c in cells if c)


def _split_pipe_row(line: str) -> list[str]:
    """Split a pipe-delimited row, handling leading/trailing pipes."""
    s = line.strip()
    # Handle leading || (Obsidian) by treating first element as empty
    s = s.removeprefix("||")
    s = s.removeprefix("|")
    s = s.removesuffix("|")
    return [c.strip() for c in s.split("|")]


# ---------------------------------------------------------------------------
# Transactions (markdown table in transactions/YYYY-MM-DD.md)
# ---------------------------------------------------------------------------


def parse_transactions(
    vault_root: Path | str, issues: list[ValidationIssue]
) -> list[TransactionRecord]:
    vault_root = _as_path(vault_root)
    tx_dir = vault_root / "transactions"
    if not tx_dir.is_dir():
        return []
    records: list[TransactionRecord] = []
    for tx_file in sorted(tx_dir.glob("*.md")):
        content = _read_file_safe(tx_file, issues)
        if content is None:
            continue
        date_str = tx_file.stem  # YYYY-MM-DD
        rows = _parse_md_table(content)
        if not rows:
            continue

        # The vault writes one file per day with one table PER SECTION
        # (Pemasukan / Pengeluaran / Transfer), each with its own header row.
        #
        # Each table is therefore parsed with its OWN header. Keeping a single
        # header for the whole file broke both directions:
        #   * header kept from the first table → the later header rows fell
        #     through to the data rows and surfaced as phantom transactions
        #     (desc='Deskripsi', cat='Kategori' / cat='Dari');
        #   * header reset at every table row → only the LAST table survived and
        #     the income/expense rows of the same file were dropped.
        # See t_b23a58f2.
        tables = _split_md_tables(rows)
        for header, table_rows in tables:
            records.extend(
                _rows_to_records(header, table_rows, date_str, tx_file, issues)
            )

        if not tables:
            for row in rows:
                issues.append(
                    ValidationIssue(
                        file_path=str(tx_file),
                        line=None,
                        entity="transaction",
                        issue="No recognizable header found in table",
                        raw="|".join(row),
                    )
                )
    return records


def _is_transaction_header(lowered: list[str]) -> bool:
    """True for a row that names the descriptive + amount columns.

    `kategori` is deliberately NOT required, so a transfer table that predates
    the `Tipe` column (`| Tanggal | Deskripsi | Jumlah | Dari | Ke |`) is still
    recognised as a table of its own. `tanggal` alone is never enough, so a
    `| Tanggal | ... |` row belonging to another table can never match.
    """
    return ("deskripsi" in lowered and "jumlah" in lowered) or (
        "description" in lowered and "amount" in lowered
    )


def _split_md_tables(rows: list[list[str]]) -> list[tuple[list[str], list[list[str]]]]:
    """Split parsed markdown rows into (header, data_rows), one entry per table."""
    tables: list[tuple[list[str], list[list[str]]]] = []
    header: list[str] | None = None
    data: list[list[str]] = []
    for row in rows:
        lowered = [c.lower() for c in row]
        if _is_transaction_header(lowered):
            if header is not None:
                tables.append((header, data))
            header = lowered
            data = []
            continue
        if header is not None:
            data.append(row)
    if header is not None:
        tables.append((header, data))
    return tables


def _rows_to_records(
    header: list[str],
    data_rows: list[list[str]],
    date_str: str,
    tx_file: Path,
    issues: list[ValidationIssue],
) -> list[TransactionRecord]:
    """Map one table's rows to records using that table's own header."""
    idx = {name: i for i, name in enumerate(header)}
    out: list[TransactionRecord] = []
    for row in data_rows:
        if not any(row):
            continue
        try:
            tx_id = (
                _cell(row, idx, "transaction_id")
                or _cell(row, idx, "id")
                or f"{date_str}-{len(out) + 1:04d}"
            )
            description = _cell(row, idx, "deskripsi") or _cell(row, idx, "description") or ""
            amount_str = _cell(row, idx, "jumlah") or _cell(row, idx, "amount") or "0"
            amount = _parse_amount(amount_str)
            category = _cell(row, idx, "kategori") or _cell(row, idx, "category")
            # `tipe` is the explicit transaction type column (Contract v2 §Event
            # Types). The transfer table also carries `Dari`/`Ke`, which are the
            # account endpoints — NOT a category. Before t_b23a58f2 the transfer
            # table read `dari` as the category and produced phantom categories
            # `BCA` / `GoPay`.
            tipe = _cell(row, idx, "tipe") or _cell(row, idx, "type")
            dari = _cell(row, idx, "dari")
            ke = _cell(row, idx, "ke")
            notes = (
                _cell(row, idx, "catatan")
                or _cell(row, idx, "notes")
                or _cell(row, idx, "keterangan")
            )
            # `account` is the FINANCIAL ACCOUNT field (Contract v2 §Common Event
            # Schema), never the transaction type — the type lives in `raw_type`.
            # A row that names no account (the canonical table has no account
            # column, and `Kategori` may hold a placeholder dash) must yield
            # None rather than a type token or a dash.
            account = _as_account(_cell(row, idx, "akun") or _cell(row, idx, "account"))
            # The canonical header has no `Dari` / `Ke`, so the transfer endpoints
            # come from the description ("Pindah dana BCA → GoPay"). Legacy
            # `Dari` / `Ke` columns and an explicit `lokasi` column still win.
            endpoints = (
                _cell(row, idx, "lokasi")
                or _cell(row, idx, "location")
                or (f"{dari} → {ke}" if dari and ke else None)
                or _transfer_endpoints(description, tipe)
            )
            out.append(
                TransactionRecord(
                    transaction_id=tx_id,
                    date=date_str,
                    description=description,
                    amount=amount,
                    category=category,
                    account=account,
                    location=endpoints,
                    notes=notes,
                    status=_cell(row, idx, "status"),
                    raw_type=tipe,
                )
            )
        except (IndexError, ValueError) as exc:
            issues.append(
                ValidationIssue(
                    file_path=str(tx_file),
                    line=None,
                    entity="transaction",
                    issue=f"Row parse error: {exc}",
                    raw="|".join(row),
                )
            )
    return out


def _cell(row: list[str], idx: dict[str, int], key: str) -> str | None:
    col = idx.get(key)
    if col is None or col >= len(row):
        return None
    val = row[col].strip()
    return val or None


# Accounts that may be named in an account cell (Contract v2 §Common Event
# Schema `account:`). Anything else — a transaction-type token, a placeholder
# dash — is not an account and must surface as None rather than as data.
_ACCOUNT_TOKENS = {"bca", "gopay", "jago", "rdn", "mandiri", "bri", "bni"}
_TYPE_TOKENS = {"income", "expense", "transfer"}
_NOT_AN_ACCOUNT = {"", "-", "—", "–", "n/a", "none", "null", "unknown", "?"}


def _as_account(value: str | None) -> str | None:
    """Return *value* when it names an account, else ``None``.

    Guards two distinct hazards that both produce garbage in
    ``TransactionRecord.account``:

    * a **transaction type** token (``income`` / ``expense`` / ``transfer``) —
      the type belongs to ``raw_type``, never to ``account`` (t_b23a58f2
      review BLOCKER);
    * an explicit placeholder (``-``, ``—``, ``N/A``) — the vault uses these
      when a column is not applicable, and they are not account names.
    """
    if value is None:
        return None
    token = value.strip().lower()
    if token in _TYPE_TOKENS or token in _NOT_AN_ACCOUNT:
        return None
    return value


def _transfer_endpoints(description: str, tipe: str | None = None) -> str | None:
    """Extract the ``Dari → Ke`` pair from a transfer description.

    The canonical transfer table has no ``Dari`` / ``Ke`` column, so the
    endpoints are only recoverable from the description, e.g.
    ``"Pindah dana BCA → GoPay"`` → ``"BCA → GoPay"``.

    Two guards keep this from inventing endpoints that are not there:

    * the leading move verb (``Pindah dana``, ``Transfer``) is stripped, so the
      result is the account pair and not the whole sentence;
    * a description that merely *mentions* an arrow — e.g. the fee row
      ``"Admin fee transfer BCA → GoPay"`` — is not a transfer and must not
      pick up an endpoint, so non-transfer rows get ``None``.

    Returns ``None`` when no usable pair is present, so callers can fall back.
    """
    if not description or (tipe or "").lower() != "transfer":
        return None
    parts = re.split(r"\s*→\s*", description)
    if len(parts) < 2:
        return None
    left, right = parts[0].strip(), parts[1].strip()
    # Drop a leading move verb / label: "Pindah dana BCA" -> "BCA".
    left = re.sub(r"^(?:pindah\s+dana|transfer)\s*", "", left, flags=re.I).strip()
    for sep in (":", " - "):
        if sep in left:
            left = left.split(sep, 1)[1].strip()
    # Drop a trailing qualifier in parentheses: "BCA (cadangan auto debet)" -> "BCA".
    right = re.sub(r"\s*\(.*$", "", right).strip() or right
    if not left or not right:
        return None
    return f"{left} → {right}"


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------


def parse_budgets(vault_root: Path | str, issues: list[ValidationIssue]) -> list[BudgetPeriod]:
    """Parse monthly-period budgets from budgets/periods/*-gaji.md."""
    vault_root = _as_path(vault_root)
    periods_dir = vault_root / "budgets" / "periods"
    if not periods_dir.is_dir():
        return []
    results: list[BudgetPeriod] = []
    for f in sorted(periods_dir.glob("*.md")):
        content = _read_file_safe(f, issues)
        if content is None:
            continue
        period = _extract_period_from_name(f.stem)
        _data, _body = _extract_frontmatter(content)
        salary = _parse_idr_amount(_extract_scalar(_body, "Gaji")) or 0
        # Parse the main allocation table
        rows = _parse_md_table(_body)
        header: list[str] | None = None
        idx_map: dict[str, int] = {}
        categories: list[BudgetCategory] = []
        total_alloc = 0
        for row in rows:
            lowered = [c.lower() for c in row]
            if (
                not header
                and any(h in lowered for h in ("pos", "position"))
                and "kategori" in lowered
                and "alokasi" in lowered
            ):
                header = lowered
                idx_map = {n: i for i, n in enumerate(header)}
                continue
            if header and _is_data_row(row):
                # Skip rows from other tables (different column count)
                if len(row) != len(header):
                    continue
                try:
                    # The "no" column should be numeric for data rows;
                    # if it's not, we've crossed into a different table
                    no_val = row[0].strip() if header[0] in ("no",) else None
                    if no_val and not re.match(r"^\d+$", no_val):
                        continue
                    pos = _cell(row, idx_map, "pos") or ""
                    # Skip sub-pos header rows and sub-category detail rows
                    if not pos or pos.lower() == "sub-pos":
                        continue
                    # Skip sub-position rows (e.g. "1.1", "1.2") — only keep main positions
                    if re.match(r"^\d+\.\d+", pos):
                        continue
                    # Skip rows where pos looks like an amount (leaked from other tables)
                    if "rp" in pos.lower():
                        continue
                    cat = _cell(row, idx_map, "kategori") or ""
                    sub = _cell(row, idx_map, "sub-kategori") or ""
                    alokasi_str = _cell(row, idx_map, "alokasi") or ""
                    alloc = _parse_amount(alokasi_str)
                    tipe = _cell(row, idx_map, "tipe") or _cell(row, idx_map, "type")
                    prio = _cell(row, idx_map, "prioritas") or _cell(row, idx_map, "priority")
                    if pos:
                        categories.append(
                            BudgetCategory(
                                position=pos,
                                category=cat or pos,
                                sub_category=sub or None,
                                allocation=alloc,
                                tipo=tipe or None,
                                priority=prio or None,
                            )
                        )
                        if pos.upper() != "SALARY":
                            total_alloc += alloc
                except (ValueError, IndexError) as exc:
                    issues.append(
                        ValidationIssue(
                            file_path=str(f),
                            line=None,
                            entity="budget",
                            issue=f"Row parse error: {exc}",
                            raw="|".join(row),
                        )
                    )
        remaining = salary - total_alloc
        results.append(
            BudgetPeriod(
                period=period,
                salary=salary,
                total_allocation=total_alloc,
                remaining=remaining,
                categories=categories,
                source_file=f"budgets/periods/{_extract_period_from_name(f.stem)}-gaji.md",
            )
        )
    return results


def _extract_period_from_name(stem: str) -> str:
    """Extract 'YYYY-MM' from filename stem like '2026-Oktober-gaji'."""
    m = re.search(r"(\d{4})-(\d{1,2})", stem)
    if m:
        mo = int(m.group(2))
        return f"{m.group(1)}-{mo:02d}"
    month_map = {
        "januari": "01",
        "februari": "02",
        "maret": "03",
        "april": "04",
        "mei": "05",
        "juni": "06",
        "juli": "07",
        "agustus": "08",
        "september": "09",
        "oktober": "10",
        "november": "11",
        "desember": "12",
        "january": "01",
        "february": "02",
        "march": "03",
        "may": "05",
        "june": "06",
        "july": "07",
        "august": "08",
        "october": "10",
        "december": "12",
    }
    m = re.search(r"(\d{4})-(.+?)-", stem, re.IGNORECASE)
    if m:
        year = m.group(1)
        month_name = m.group(2).lower()
        if month_name in month_map:
            return f"{year}-{month_map[month_name]}"
    return stem


def _is_valid_position(val: str) -> bool:
    return val.replace(".", "").replace(")", "").replace(
        "(", ""
    ).strip().isdigit() or val.upper().startswith("SALARY")


def _is_data_row(row: list[str]) -> bool:
    if not row:
        return False
    first = row[0].strip()
    return not (not first or _is_separator_row(row))


def _extract_scalar(text: str, label: str) -> str | None:
    """Find a `**Label:** value` pattern and return value string.

    Also handles `| label | value |` markdown table format as a fallback.
    """
    # First: `**Label:** value` pattern
    pattern = rf"\*\*{re.escape(label)}:\*\*\s*(.+?)(?:\n|$)"
    m = re.search(pattern, text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    # Fallback: `| label | value |` or `|| label | value ||` table row format
    for line in text.splitlines():
        stripped = line.strip()
        # Normalize: strip leading/trailing pipes
        s = stripped.strip("|").strip()
        cells = [c.strip() for c in s.split("|")]
        if len(cells) < 2:
            continue
        # Check if first cell matches label
        if cells[0].lower() == label.lower():
            val = cells[1]
            if val and "---" not in val:
                return val
    return None


# ---------------------------------------------------------------------------
# Master budget (summary view)
# ---------------------------------------------------------------------------


def parse_master_budget(
    vault_root: Path | str, issues: list[ValidationIssue]
) -> BudgetSummary | None:
    vault_root = _as_path(vault_root)
    f = vault_root / "budgets" / "master-budget.md"
    content = _read_file_safe(f, issues)
    if content is None:
        return None
    salary = _parse_idr_amount(_extract_scalar(content, "Gaji")) or 0
    total_alloc_str = _extract_scalar(content, "Total Alokasi")
    total_alloc = _parse_idr_amount(total_alloc_str) if total_alloc_str else 0
    sisa_str = _extract_scalar(content, "Sisa")
    remaining = _parse_idr_amount(sisa_str) if sisa_str else 0

    # Parse the main budget table (rows with category, amount)
    rows = _parse_md_table(content)
    categories: list[BudgetCategory] = []
    header: list[str] | None = None
    for row in rows:
        lowered = [c.lower() for c in row]
        if not header and "kategori" in lowered and "jumlah" in lowered:
            header = lowered
            continue
        if header and _is_data_row(row) and not _is_salary_row(row):
            idx_map = {n: i for i, n in enumerate(header)}
            # Only accept rows with the same column count as header
            if len(row) != len(header):
                continue
            pos = _cell(row, idx_map, "pos") or ""
            cat = _cell(row, idx_map, "kategori") or ""
            sub = _cell(row, idx_map, "sub-kategori")
            alokasi_str = _cell(row, idx_map, "jumlah") or ""
            alloc = _parse_amount(alokasi_str)
            tipe = _cell(row, idx_map, "tipe")
            prio = _cell(row, idx_map, "prioritas")
            if pos and not _is_summary_row(row):
                categories.append(
                    BudgetCategory(
                        position=pos,
                        category=cat or pos,
                        sub_category=sub or None,
                        allocation=alloc,
                        tipo=tipe or None,
                        priority=prio or None,
                    )
                )
    alloc_pct = (total_alloc / salary * 100) if salary else 0.0
    return BudgetSummary(
        salary=salary,
        total_allocation=total_alloc,
        remaining=remaining,
        allocation_pct=round(alloc_pct, 1),
        categories=categories,
        source_file="budgets/master-budget.md",
    )


def _is_salary_row(row: list[str]) -> bool:
    return any("income" in c.lower() for c in row)


def _is_summary_row(row: list[str]) -> bool:
    joined = " ".join(row).lower()
    return "total" in joined or "catatan" in joined or joined.startswith("> ")


# ---------------------------------------------------------------------------
# Actuals
# ---------------------------------------------------------------------------


def parse_actuals(vault_root: Path | str, issues: list[ValidationIssue]) -> list[ActualSummary]:
    """Parse closing reports from actuals/YYYY-MM-closing.md."""
    vault_root = _as_path(vault_root)
    actuals_dir = vault_root / "budgets" / "actuals"
    if not actuals_dir.is_dir():
        return []
    results: list[ActualSummary] = []
    for f in sorted(actuals_dir.glob("*.md")):
        content = _read_file_safe(f, issues)
        if content is None:
            continue
        data, body = _extract_frontmatter(content)
        period = str(data.get("period", "")) or _infer_period(f.name, "-closing")
        closing_date = str(data.get("closing_date", ""))
        budget = _parse_idr_amount(_extract_scalar(body, "budget")) or 0
        actual = _parse_idr_amount(_extract_scalar(body, "actual")) or 0
        variance = _parse_idr_amount(_extract_scalar(body, "variance")) or (actual - budget)
        variance_pct_raw = _extract_scalar(body, "variance_pct")
        variance_pct = (
            _parse_pct(variance_pct_raw) if variance_pct_raw else _calc_pct(variance, budget)
        )

        # Parse breakdown table
        rows = _parse_md_table(body)
        header: list[str] | None = None
        lines: list[ActualLine] = []
        for row in rows:
            lowered = [c.lower() for c in row]
            if not header and "pos" in lowered and "budget" in lowered:
                header = lowered
                continue
            if header and _is_data_row(row):
                idx_map = {n: i for i, n in enumerate(header)}
                pos = _cell(row, idx_map, "pos") or ""
                cat = _cell(row, idx_map, "kategori") or ""
                tipe = _cell(row, idx_map, "jenis") or _cell(row, idx_map, "tipe")
                bud = _parse_amount(_cell(row, idx_map, "budget") or "0")
                act = _parse_amount(_cell(row, idx_map, "actual") or "0")
                var = _parse_amount(_cell(row, idx_map, "variance") or "0")
                if pos and not _is_summary_row(row):
                    lines.append(
                        ActualLine(
                            position=pos,
                            category=cat,
                            tipo=tipe,
                            budget=bud,
                            actual=act,
                            variance=var,
                        )
                    )
        results.append(
            ActualSummary(
                period=period,
                closing_date=closing_date,
                budget=budget,
                actual=actual,
                variance=variance,
                variance_pct=variance_pct,
                lines=lines,
                source_file=f"budgets/actuals/{f.name}",
            )
        )
    return results


def _calc_pct(variance: int, budget: int) -> float:
    if budget == 0:
        return 0.0
    return round(variance / budget * 100, 1)


def _parse_pct(text: str | None) -> float:
    if not text:
        return 0.0
    cleaned = text.strip().replace("%", "")
    try:
        return float(cleaned.replace(",", "."))
    except ValueError:
        return 0.0


def _infer_period(filename: str, suffix: str) -> str:
    m = re.search(r"(\d{4})-(\d{1,2})", filename.replace(suffix, ""))
    if m:
        mo = int(m.group(2))
        return f"{m.group(1)}-{mo:02d}"
    return filename


# ---------------------------------------------------------------------------
# Liabilities
# ---------------------------------------------------------------------------


def parse_liabilities(
    vault_root: Path | str, issues: list[ValidationIssue]
) -> list[LiabilityRecord]:
    vault_root = _as_path(vault_root)
    f = vault_root / "liabilities" / "hutang.md"
    content = _read_file_safe(f, issues)
    if content is None:
        return []
    records: list[LiabilityRecord] = []
    sections = _split_sections(content)
    for header, body in sections:
        if not header.startswith("## "):
            continue
        name = header[3:].strip()
        # Strip leading numbering like "1." / "1)" from section name
        name = re.sub(r"^\d+[\.\)]\s*", "", name)
        if name == "Daftar Hutang":
            continue
        # Extract fields
        amount_str = _extract_section_field(body, "Jumlah") or _extract_section_field(
            body, "Jumlah Per Bulan"
        )
        amount = _parse_amount(amount_str) if amount_str else 0
        due = _normalize_date(_extract_section_field(body, "Jatuh Tempo"))
        status_raw = _extract_section_field(body, "Status")
        status = status_raw.strip() if status_raw else None
        source_fund = _extract_section_field(body, "Sumber Bayar") or _extract_section_field(
            body, "Sumber Bayar/Dana"
        )
        remaining_months_raw = _extract_section_field(body, "Sisa Bulan")
        remaining_months = _safe_int(remaining_months_raw)
        remaining_balance_raw = _extract_section_field(body, "Sisa Hutang")
        remaining_balance = _parse_amount(remaining_balance_raw) if remaining_balance_raw else None
        notes = _extract_section_field(body, "Catatan")
        kind = "installment" if remaining_months is not None and remaining_months > 1 else "single"
        records.append(
            LiabilityRecord(
                creditor=name,
                amount=amount,
                due_date=due,
                status=status,
                source_fund=source_fund,
                remaining_months=remaining_months,
                remaining_balance=remaining_balance,
                notes=notes,
                kind=kind,
            )
        )
    return records


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Split markdown into (header_line, body) sections based on ## headers."""
    lines = text.splitlines()
    sections: list[tuple[str, str]] = []
    current_header = ""
    current_lines: list[str] = []
    for line in lines:
        if line.startswith("## "):
            if current_header:
                sections.append((current_header, "\n".join(current_lines)))
            current_header = line
            current_lines = []
        else:
            if current_header:
                current_lines.append(line)
    if current_header:
        sections.append((current_header, "\n".join(current_lines)))
    return sections


def _extract_section_field(text: str, field: str) -> str | None:
    pattern = rf"^-\s*\*\*{re.escape(field)}:\*\*\s*(.+?)(?:\n|$)"
    m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    if m:
        return m.group(1).strip()
    return None


def _safe_int(val: str | None) -> int | None:
    if not val:
        return None
    try:
        return int(val.strip())
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Receivables
# ---------------------------------------------------------------------------


def parse_receivables(
    vault_root: Path | str, issues: list[ValidationIssue]
) -> list[ReceivableRecord]:
    vault_root = _as_path(vault_root)
    f = vault_root / "receivables" / "receivables.md"
    content = _read_file_safe(f, issues)
    if content is None:
        return []
    records: list[ReceivableRecord] = []
    # Check if "Tidak ada piutang aktif"
    if re.search(r"tidak ada.*piutang", content, re.IGNORECASE):
        return []
    # Parse markdown table
    rows = _parse_md_table(content)
    header: list[str] | None = None
    idx_map: dict[str, int] = {}
    for row in rows:
        lowered = [c.lower() for c in row]
        if not header and "nama peminjam" in lowered and "jumlah" in lowered:
            header = lowered
            idx_map = {n: i for i, n in enumerate(header)}
            continue
        if header and _is_data_row(row) and not _is_empty_row(row):
            try:
                name = _cell(row, idx_map, "nama peminjam") or ""
                if not name or name.startswith("_"):
                    continue
                amount_str = _cell(row, idx_map, "jumlah") or "0"
                loan_date = _normalize_date(
                    _cell(row, idx_map, "tanggal pinjam") or _cell(row, idx_map, "loan_date")
                )
                due = _normalize_date(
                    _cell(row, idx_map, "jatuh tempo") or _cell(row, idx_map, "due_date")
                )
                status = _cell(row, idx_map, "status")
                notes = _cell(row, idx_map, "catatan")
                records.append(
                    ReceivableRecord(
                        borrower=name,
                        amount=_parse_amount(amount_str),
                        loan_date=loan_date,
                        due_date=due,
                        status=status,
                        notes=notes,
                    )
                )
            except (ValueError, IndexError) as exc:
                issues.append(
                    ValidationIssue(
                        file_path=str(f),
                        line=None,
                        entity="receivable",
                        issue=f"Row parse error: {exc}",
                        raw="|".join(row),
                    )
                )
    return records


def _is_empty_row(row: list[str]) -> bool:
    return all(not c.strip() for c in row) or any("diisi" in c.lower() for c in row)


# ---------------------------------------------------------------------------
# Investments (event-type YAML in investment/*.md)
# ---------------------------------------------------------------------------


def parse_investments(
    vault_root: Path | str, issues: list[ValidationIssue]
) -> list[InvestmentSummary]:
    vault_root = _as_path(vault_root)
    inv_root = vault_root / "assets" / "investment"
    if not inv_root.is_dir():
        return []
    results: list[InvestmentSummary] = []
    for md in sorted(inv_root.rglob("*.md")):
        content = _read_file_safe(md, issues)
        if content is None:
            continue
        data, _body = _extract_frontmatter(content)
        unknown_schema = _validate_schema_version(data, md, issues)
        currency_default = str(data.get("currency_default", "IDR"))
        events = _parse_event_records(content, md, issues)
        valuations: list[InvestmentValuation] = []
        holdings: list[InvestmentHolding] = []
        for ev in events:
            if ev.event_type == "investment_valuation":
                valuations.append(
                    InvestmentValuation(
                        date=ev.date or "",
                        amount=ev.amount or 0.0,
                        currency=ev.currency,
                        valuation_type=ev.category or "current",
                        record_status=ev.record_status,
                        notes=ev.notes,
                    )
                )
            elif ev.event_type == "investment_buy":
                ticker_val = (
                    ev.counterparty or (ev.unknown.get("ticker") if ev.unknown else None) or ""
                )
                holdings.append(
                    InvestmentHolding(
                        ticker=str(ticker_val),
                        currency=ev.currency,
                        amount=ev.amount or 0.0,
                        notes=ev.notes,
                        record_status=ev.record_status,
                    )
                )
        results.append(
            InvestmentSummary(
                portfolio_file=str(md.relative_to(vault_root)),
                currency_default=currency_default,
                valuations=valuations,
                holdings=holdings,
                raw_events=events,
                unknown_schema_version=unknown_schema,
            )
        )
    return results


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------


def parse_assets(vault_root: Path | str, issues: list[ValidationIssue]) -> AssetSummary | None:
    vault_root = _as_path(vault_root)
    f = vault_root / "assets" / "savings.md"
    content = _read_file_safe(f, issues)
    if content is None:
        return None
    sections = _split_sections(content)

    def find_section(title_substr: str) -> tuple[str, str] | None:
        for h, b in sections:
            if title_substr.lower() in h.lower():
                return h, b
        return None

    def parse_asset_record(title_substr: str) -> AssetRecord:
        sec = find_section(title_substr)
        if not sec:
            return AssetRecord(name=title_substr, current=0)
        body = sec[1]
        current_str = _extract_section_field(body, "Kondisi aktual") or _extract_section_field(
            body, "Saldo"
        )
        current = _parse_amount(current_str) if current_str else 0
        alloc_str = _extract_section_field(body, "Alokasi bulanan")
        target_str = _extract_section_field(
            body, "Target jangka panjang"
        ) or _extract_section_field(body, "Target")
        status_raw = _extract_section_field(body, "Status")
        return AssetRecord(
            name=title_substr,
            current=current,
            allocation=_parse_amount(alloc_str) if alloc_str else None,
            target=_parse_amount(target_str) if target_str else None,
            status=status_raw.strip() if status_raw else None,
        )

    ef = parse_asset_record("Emergency Fund")
    cs = parse_asset_record("Tabungan Anak")
    tf = parse_asset_record("Trading Fund")
    fc_raw = _extract_section_field(content, "Dana Bebas")
    fc = AssetRecord(name="Dana Bebas", current=0)
    if fc_raw:
        fc_val = _parse_amount(fc_raw.replace("Dana Bebas", ""))
        fc = AssetRecord(name="Dana Bebas", current=fc_val)

    investments = parse_investments(vault_root, issues)
    total_assets = ef.current + cs.current + tf.current + fc.current
    for inv in investments:
        for val in inv.valuations:
            if val.valuation_type == "current":
                if val.currency == "USD":
                    # Approximate conversion — not ideal, but fallback
                    total_assets += int(val.amount * 16000)
                else:
                    total_assets += int(val.amount)

    return AssetSummary(
        emergency_fund=ef,
        child_savings=cs,
        trading_fund=tf,
        free_cash=fc,
        investments=investments,
        source_file="assets/savings.md",
        total_assets=total_assets,
        unknown_schema_version=any(inv.unknown_schema_version for inv in investments),
    )


# ---------------------------------------------------------------------------
# Planned expenses (JSON)
# ---------------------------------------------------------------------------


def parse_planned_expenses(
    vault_root: Path | str, issues: list[ValidationIssue]
) -> list[PlannedExpense]:
    vault_root = _as_path(vault_root)
    f = vault_root / "budgets" / "planned-expenses.json"
    content = _read_file_safe(f, issues)
    if content is None:
        return []
    try:
        data = yaml.safe_load(content)
        if not isinstance(data, dict):
            return []
    except yaml.YAMLError as exc:
        issues.append(
            ValidationIssue(
                file_path=str(f),
                line=None,
                entity="planned_expense",
                issue=f"JSON parse error: {exc}",
                raw=None,
            )
        )
        return []

    records: list[PlannedExpense] = []
    data.pop("meta", {})
    for period_key, period_data in data.items():
        if period_key in ("meta",):
            continue
        if not isinstance(period_data, dict):
            continue
        for exp_id, exp in period_data.items():
            if not isinstance(exp, dict):
                continue
            try:
                records.append(
                    PlannedExpense(
                        id=exp_id,
                        period=period_key,
                        description=exp.get("description", ""),
                        amount=int(exp.get("amount", 0)),
                        due_date=_normalize_date(exp.get("due_date")),
                        source_fund=exp.get("source_fund"),
                        status=exp.get("status", "planned"),
                    )
                )
            except (ValueError, TypeError) as exc:
                issues.append(
                    ValidationIssue(
                        file_path=str(f),
                        line=None,
                        entity="planned_expense",
                        issue=f"Item parse error: {exc}",
                        raw=str(exp),
                    )
                )
    return records


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def _as_path(vault_root: Path | str) -> Path:
    """Coerce vault path to Path object."""
    return Path(vault_root) if isinstance(vault_root, str) else vault_root


def parse_summary(vault_root: Path | str) -> ParseSummary:
    vault_root = _as_path(vault_root)
    issues: list[ValidationIssue] = []
    versions: set[str] = set()
    unknown_versions: set[str] = set()
    files_scanned = 0

    # Walk all .md and .csv files, check schema_version in frontmatter
    for f in vault_root.rglob("*"):
        if not f.is_file():
            continue
        if f.suffix not in (".md", ".csv", ".json"):
            continue
        files_scanned += 1
        try:
            content = _read_text(f)
        except OSError:
            continue
        data, _ = _extract_frontmatter(content)
        sv = data.get("schema_version")
        if sv is not None:
            sv_str = str(sv)
            versions.add(sv_str)
            if sv_str not in KNOWN_SCHEMA_VERSIONS:
                unknown_versions.add(sv_str)

    # Count entities
    entities: dict[str, int] = {}
    entities["transactions"] = len(parse_transactions(vault_root, issues))
    budgets = parse_master_budget(vault_root, issues)
    if budgets:
        entities["budgets"] = len(budgets.categories)
    actuals = parse_actuals(vault_root, issues)
    entities["actuals"] = len(actuals)
    entities["liabilities"] = len(parse_liabilities(vault_root, issues))
    entities["receivables"] = len(parse_receivables(vault_root, issues))
    entities["investments"] = len(parse_investments(vault_root, issues))
    entities["assets"] = 1 if parse_assets(vault_root, issues) else 0
    entities["planned_expenses"] = len(parse_planned_expenses(vault_root, issues))

    return ParseSummary(
        schema_versions_found=sorted(versions),
        unknown_schema_versions=sorted(unknown_versions),
        files_scanned=files_scanned,
        entities=entities,
        issues=issues,
    )


# ---------------------------------------------------------------------------
# Timeline
# ---------------------------------------------------------------------------


def parse_timeline(vault_root: Path | str) -> TimelineResponse:
    vault_root = _as_path(vault_root)
    issues: list[ValidationIssue] = []
    entries: list[TimelineEntry] = []

    # Transactions
    for tx in parse_transactions(vault_root, issues):
        entries.append(
            TimelineEntry(
                date=tx.date,
                description=tx.description,
                amount=tx.amount,
                category=tx.category,
                kind="transaction",
                source="transactions",
            )
        )
    # Liabilities
    for liab in parse_liabilities(vault_root, issues):
        entries.append(
            TimelineEntry(
                date=liab.due_date or "",
                description=f"Hutang: {liab.creditor}",
                amount=liab.amount,
                category="liability",
                kind="liability",
                source="liabilities",
            )
        )
    # Investments
    for inv in parse_investments(vault_root, issues):
        for val in inv.valuations:
            entries.append(
                TimelineEntry(
                    date=val.date,
                    description=f"Investment valuation: {inv.portfolio_file}",
                    amount=int(val.amount),
                    category=None,
                    kind="investment",
                    source=inv.portfolio_file,
                )
            )
    # Actuals
    for act in parse_actuals(vault_root, issues):
        entries.append(
            TimelineEntry(
                date=act.closing_date,
                description=f"Actual: {act.period}",
                amount=act.actual,
                category="actual",
                kind="actual",
                source=f"budgets/actuals/{act.period}-closing.md",
            )
        )

    entries.sort(key=lambda e: (e.date or "9999", e.kind))
    return TimelineResponse(entries=entries)


# ---------------------------------------------------------------------------
# Full dashboard
# ---------------------------------------------------------------------------


def parse_dashboard(vault_root: Path | str) -> DashboardSnapshot:
    vault_root = _as_path(vault_root)
    issues: list[ValidationIssue] = []
    budgets = parse_budgets(vault_root, issues)
    actuals = parse_actuals(vault_root, issues)
    transactions = parse_transactions(vault_root, issues)
    liabilities = parse_liabilities(vault_root, issues)
    receivables = parse_receivables(vault_root, issues)
    investments = parse_investments(vault_root, issues)
    assets = parse_assets(vault_root, issues)
    planned = parse_planned_expenses(vault_root, issues)
    timeline = parse_timeline(vault_root)

    budget_summaries = [
        BudgetSummary(
            salary=b.salary,
            total_allocation=b.total_allocation,
            remaining=b.remaining,
            allocation_pct=round(b.total_allocation / b.salary * 100, 1) if b.salary else 0.0,
            categories=b.categories,
            source_file=b.source_file,
        )
        for b in budgets
    ]

    return DashboardSnapshot(
        summary=parse_summary(vault_root),
        budgets=budget_summaries,
        actuals=actuals,
        transactions=transactions,
        liabilities=liabilities,
        receivables=receivables,
        investments=investments,
        assets=[a for a in [assets] if a],
        planned_expenses=planned,
        timeline=timeline,
    )
