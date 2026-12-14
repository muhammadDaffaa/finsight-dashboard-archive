"""Pydantic models for Finsight Ledger data layer.

All amount fields are stored as integer IDR cents-free sub-units (i.e.,
nominal Rupiah as int). USD amounts use float. Dates are ISO strings
YYYY-MM-DD. Models are read-only mirrors of the Obsidian vault.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Shared
# ---------------------------------------------------------------------------


class ValidationIssue(BaseModel):
    """A parsing problem reported instead of being silently dropped."""

    model_config = ConfigDict(extra="forbid")

    file_path: str
    line: int | None = None
    entity: str
    issue: str
    raw: str | None = None


class EventRecord(BaseModel):
    """Generic ledger event captured from YAML event-type blocks.

    Fields not found in source use safe fallbacks:
      - amount -> 0
      - currency -> 'IDR'
      - record_status -> 'confirmed'
      - notes -> ''
      - tags -> []
      - unknown -> {} captures contract fields we don't model explicitly.
    """

    model_config = ConfigDict(extra="allow")

    event_type: str
    id: str | None = None
    date: str | None = None
    amount: int | float | None = None
    currency: str = "IDR"
    account: str | None = None
    counterparty: str | None = None
    category: str | None = None
    record_status: str = "confirmed"
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)
    created_at: str | None = None
    sup: str | None = None  # correction superseding id

    unknown: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------


class TransactionRecord(BaseModel):
    """A realized money movement from transactions/YYYY-MM-DD.md tables."""

    model_config = ConfigDict(extra="forbid")

    transaction_id: str
    date: str
    description: str
    amount: int
    category: str | None = None
    account: str | None = None
    location: str | None = None
    notes: str | None = None
    status: str | None = None
    raw_type: str | None = None  # expense / income / transfer / debt_opened / etc


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------


class BudgetCategory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: str
    category: str
    sub_category: str | None = None
    allocation: int
    tipo: str | None = None
    priority: str | None = None


class BudgetPeriod(BaseModel):
    """Monthly-period budget parsed from budgets/periods/YYYY-MM-gaji.md."""

    model_config = ConfigDict(extra="forbid")

    period: str  # YYYY-MM
    salary: int
    total_allocation: int
    remaining: int
    categories: list[BudgetCategory]
    source_file: str


class BudgetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    salary: int
    total_allocation: int
    remaining: int
    allocation_pct: float
    categories: list[BudgetCategory]
    source_file: str
    # Set True when the source file declares a schema_version we don't model.
    # Parser still parses recognised fields; caller can render an "unknown schema"
    # banner in the UI.
    unknown_schema_version: bool = False


# ---------------------------------------------------------------------------
# Actuals
# ---------------------------------------------------------------------------


class ActualLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position: str
    category: str
    tipo: str | None = None
    budget: int
    actual: int
    variance: int


class ActualSummary(BaseModel):
    """Closing/actual report parsed from actuals/YYYY-MM-closing.md."""

    model_config = ConfigDict(extra="forbid")

    period: str
    closing_date: str
    budget: int
    actual: int
    variance: int
    variance_pct: float
    lines: list[ActualLine]
    source_file: str


# ---------------------------------------------------------------------------
# Liabilities
# ---------------------------------------------------------------------------


class LiabilityRecord(BaseModel):
    """A liability entry from liabilities/hutang.md or planned-expenses.json."""

    model_config = ConfigDict(extra="forbid")

    creditor: str
    amount: int
    due_date: str | None = None
    status: str | None = None
    source_fund: str | None = None
    category: str | None = None
    remaining_months: int | None = None
    remaining_balance: int | None = None
    notes: str | None = None
    kind: str = "single"  # single | installment


# ---------------------------------------------------------------------------
# Receivables
# ---------------------------------------------------------------------------


class ReceivableRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    borrower: str
    amount: int
    loan_date: str | None = None
    due_date: str | None = None
    status: str | None = None
    notes: str | None = None


# ---------------------------------------------------------------------------
# Investments
# ---------------------------------------------------------------------------


class InvestmentHolding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticker: str
    currency: str
    amount: float
    notes: str | None = None
    record_status: str = "confirmed"


class InvestmentValuation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    amount: float
    currency: str
    valuation_type: str
    record_status: str = "confirmed"
    notes: str | None = None


class InvestmentSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    portfolio_file: str
    currency_default: str
    valuations: list[InvestmentValuation]
    holdings: list[InvestmentHolding]
    raw_events: list[EventRecord]
    # True when this portfolio file's frontmatter schema_version is unknown.
    unknown_schema_version: bool = False


# ---------------------------------------------------------------------------
# Assets
# ---------------------------------------------------------------------------


class AssetRecord(BaseModel):
    """Savings/asset line parsed from assets/savings.md."""

    model_config = ConfigDict(extra="forbid")

    name: str
    current: int
    allocation: int | None = None
    target: int | None = None
    status: str | None = None


class AssetSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    emergency_fund: AssetRecord
    child_savings: AssetRecord
    trading_fund: AssetRecord
    free_cash: AssetRecord
    investments: list[InvestmentSummary]
    source_file: str
    total_assets: int
    # True when sources declare an unrecognised schema_version (tolerance flag
    # for future vault schema evolution).
    unknown_schema_version: bool = False


# ---------------------------------------------------------------------------
# API responses
# ---------------------------------------------------------------------------


class PlannedExpense(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    period: str
    description: str
    amount: int
    due_date: str | None = None
    source_fund: str | None = None
    status: str = "planned"


class ParseSummary(BaseModel):
    """Summary endpoint payload."""

    model_config = ConfigDict(extra="forbid")

    schema_versions_found: list[str]
    unknown_schema_versions: list[str]
    files_scanned: int
    entities: dict[str, int]
    issues: list[ValidationIssue]


class TimelineEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    description: str
    amount: int
    category: str | None = None
    kind: str  # transaction | budget | actual | liability | investment | asset
    source: str


class TimelineResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list[TimelineEntry]


class DashboardSnapshot(BaseModel):
    """Top-level dashboard endpoint combining all entities."""

    model_config = ConfigDict(extra="forbid")

    summary: ParseSummary
    budgets: list[BudgetSummary]
    actuals: list[ActualSummary]
    transactions: list[TransactionRecord]
    liabilities: list[LiabilityRecord]
    receivables: list[ReceivableRecord]
    investments: list[InvestmentSummary]
    assets: list[AssetSummary]
    planned_expenses: list[PlannedExpense]
    timeline: TimelineResponse
