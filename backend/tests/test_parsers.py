"""Tests for ledger_parser — synthetic fixture data only."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from ledger_parser.parsers import (
    parse_actuals,
    parse_assets,
    parse_budgets,
    parse_dashboard,
    parse_investments,
    parse_liabilities,
    parse_planned_expenses,
    parse_receivables,
    parse_summary,
    parse_timeline,
    parse_transactions,
)

# ---------------------------------------------------------------------------
# Fixtures: synthetic vault
# ---------------------------------------------------------------------------


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    """Create a synthetic vault with all entity types."""

    # Schema v2 file (used for schema version detection)
    (tmp_path / "budgets").mkdir(parents=True)
    (tmp_path / "transactions").mkdir()
    (tmp_path / "liabilities").mkdir()
    (tmp_path / "receivables").mkdir()
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "investment" / "us").mkdir(parents=True)
    (tmp_path / "assets" / "investment" / "id").mkdir(parents=True)

    # --- Budgets (period) ---
    (tmp_path / "budgets" / "periods").mkdir()
    (tmp_path / "budgets" / "periods" / "2026-October-gaji.md").write_text(
        """---
schema_version: "2"
period: "2026-10"
---

**Gaji:** Rp13.000.000

|| No || Pos || Kategori || Sub-Kategori || Alokasi || Realisasi || Selisih || Status || Prioritas ||
|| 1 || SALARY || Income || || Rp13.000.000 || Rp0 || Rp0 || - || - ||
|| 2 || Core Living || Fixed || || Rp3.650.000 || Rp0 || Rp0 || - || High ||
|| 3 || Food || Flexible || || Rp0 || Rp0 || Rp0 || - || Medium ||
|| 4 || Groceries || Flexible || || Rp2.000.000 || Rp0 || Rp0 || - || Medium ||
|| 5 || Transport || Flexible || || Rp300.000 || Rp0 || Rp0 || - || Medium ||
|| 6 || Lifestyle || Optional || || Rp500.000 || Rp0 || Rp0 || - || Low ||
|| 7 || Obligation || Fixed || || Rp3.460.000 || Rp0 || Rp0 || - || High ||
|| 8 || Health || Flexible || || Rp0 || Rp0 || Rp0 || - || Medium ||
|| 9 || Financial Allocation || Reserve || || Rp1.700.000 || Rp0 || Rp0 || - || High ||
|| 10 || Future/Sinking Fund || Reserve || || Rp0 || Rp0 || Rp0 || - || Low ||
|| 11 || Baby Needs || Fixed || || Rp880.000 || Rp0 || Rp0 || - || High ||
|| 12 || Charity || Reserve || || Rp0 || Rp0 || Rp0 || - || Low ||

**Total Sub-Alokasi:** Rp0
""",
        encoding="utf-8",
    )

    # --- Master budget ---
    (tmp_path / "budgets" / "master-budget.md").write_text(
        """---
schema_version: "2"
---

**Gaji:** Rp13.000.000
**Total Alokasi:** Rp12.490.000
**Sisa:** Rp510.000

|| No || Pos || Kategori || Jumlah || Status ||
|| 1 || Core Living || Fixed || Rp3.650.000 || - ||
|| 2 || Food || Flexible || Rp0 || - ||
|| 3 || Groceries || Flexible || Rp2.000.000 || - ||
|| 4 || Transport || Flexible || Rp300.000 || - ||
|| 5 || Lifestyle || Optional || Rp500.000 || - ||
|| 6 || Obligation || Fixed || Rp3.460.000 || - ||
|| 7 || Health || Flexible || Rp0 || - ||
|| 8 || Financial Allocation || Reserve || Rp1.700.000 || - ||
|| 9 || Future/Sinking Fund || Reserve || Rp0 || - ||
|| 10 || Baby Needs || Fixed || Rp880.000 || - ||
|| 11 || Charity || Reserve || Rp0 || - ||
|| 12 || Dana Darurat || Reserve || Rp1.300.000 || - ||

**Total:** Rp12.490.000
""",
        encoding="utf-8",
    )

    # --- Actuals ---
    (tmp_path / "budgets" / "actuals").mkdir()
    (tmp_path / "budgets" / "actuals" / "2026-Oktober-closing.md").write_text(
        """---
schema_version: "2"
period: "2026-10"
closing_date: "2026-10-11"
---

| budget | Rp11.890.000 |
| actual | Rp0 |
| variance_pct | -100.0% |

|| Pos || Kategori || Jenis || Budget || Actual || Variance ||
|| Cicilan Mobil || Cicilan Mobil || fixed || Rp3.210.000 || Rp0 || Rp3.210.000 ||
|| Sewa Rumah || Sewa || fixed || Rp2.500.000 || Rp0 || Rp2.500.000 ||
|| Makan Dapur || Makanan || flexible || Rp2.000.000 || Rp0 || Rp2.000.000 ||
""",
        encoding="utf-8",
    )

    # --- Liabilities ---
    (tmp_path / "liabilities" / "hutang.md").write_text(
        """---
schema_version: "2"
---

## Daftar Hutang

## 1. PT Bont
- **Jumlah:** Rp5.000.000
- **Jatuh Tempo:** 2026-10-15
- **Status:** active
- **Sisa Bulan:** 12
- **Sumber Bayar:** Gaji

## 2. Kartu Kredit
- **Jumlah:** Rp3.000.000
- **Status:** active
- **Sisa Bulan:** 1
""",
        encoding="utf-8",
    )

    # --- Receivables ---
    (tmp_path / "receivables" / "receivables.md").write_text(
        """---
schema_version: "2"
---

|| Nama Peminjam || Jumlah || Tanggal Pinjam || Jatuh Tempo || Status || Catatan ||
|| Arif || Rp500.000 || 2026-09-01 || 2026-10-01 || paid || - ||
""",
        encoding="utf-8",
    )

    # --- Investments ---
    (tmp_path / "assets" / "investment" / "us" / "us-stocks.md").write_text(
        """---
schema_version: "2"
currency_default: USD
---

- event_type: investment_valuation
  id: val-001
  date: 2026-10-10
  amount: 1500.00
  currency: USD
  category: current

- event_type: investment_valuation
  id: val-002
  date: 2026-09-10
  amount: 1400.00
  currency: USD
  category: cost_basis
""",
        encoding="utf-8",
    )

    # --- Assets (savings) ---
    (tmp_path / "assets" / "savings.md").write_text(
        """---
schema_version: "2"
---

## Emergency Fund
- **Kondisi aktual:** Rp10.000.000
- **Alokasi bulanan:** Rp1.000.000
- **Target jangka panjang:** Rp20.000.000
- **Status:** on track

## Tabungan Anak
- **Kondisi aktual:** Rp5.000.000
- **Status:** good
""",
        encoding="utf-8",
    )

    # --- Planned expenses ---
    (tmp_path / "budgets" / "planned-expenses.json").write_text(
        json.dumps(
            {
                "meta": {"version": "1"},
                "2026-10": {
                    "exp-001": {
                        "description": "Annual insurance premium",
                        "amount": 5000000,
                        "due_date": "2026-10-20",
                        "source_fund": "Gaji",
                        "status": "planned",
                    },
                    "exp-002": {
                        "description": "Car maintenance",
                        "amount": 3000000,
                        "status": "planned",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # --- Transactions ---
    (tmp_path / "transactions" / "2026-10-09.md").write_text(
        """---
schema_version: "2"
---

|| Transaction ID || Tanggal || Deskripsi || Kategori || Jumlah || Tipe || Status ||
|| TX-001 || 2026-10-09 || Makan siang || Food || Rp50.000 || expense || confirmed ||
|| TX-002 || 2026-10-09 || Belanja || Lifestyle || Rp200.000 || expense || confirmed ||
""",
        encoding="utf-8",
    )

    return tmp_path


# ---------------------------------------------------------------------------
# Transaction tests
# ---------------------------------------------------------------------------


class TestTransactions:
    def test_transactions_parsed(self, vault, issues):
        txs = parse_transactions(vault, issues)
        assert len(txs) == 2
        assert txs[0].description == "Makan siang"
        assert txs[0].amount == 50000
        assert txs[1].category == "Lifestyle"

    def test_empty_transactions_dir(self, tmp_path, issues):
        (tmp_path / "transactions").mkdir()
        assert parse_transactions(tmp_path, issues) == []

    def test_transaction_safe_fallback(self, tmp_path, issues):
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-01-01.md").write_text(
            "| Date | Description | Amount |\n|------|-------------|--------|\n| 2026-01-01 | Missing fields | |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        assert len(txs) == 1
        assert txs[0].amount == 0

    def test_multi_table_file_parses_every_table(self, tmp_path, issues):
        """One file = one table per section; every header row must be honoured.

        Regression for t_b23a58f2: a single file-wide header made only the LAST
        table parse, and read the other header rows as phantom transactions.
        """
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-10-23.md").write_text(
            "# Transaksi Harian - 2026-10-23\n\n"
            "## Pemasukan\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Gaji masuk | Rp13.413.487 | income | SALARY | gaji |\n\n"
            "## Pengeluaran\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Netflix | Rp40.000 | expense | Lifestyle | subscription |\n\n"
            "## Transfer (bukan income / bukan expense)\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags | Dari | Ke |\n"
            "|---------|-----------|--------|------|----------|------|------|-----|\n"
            "| 2026-10-23 | Pindah dana BCA → GoPay | Rp8.376.262 | transfer | — | t | BCA | GoPay |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        # no header row may surface as a transaction
        assert len(txs) == 3
        assert {t.description for t in txs} == {"Gaji masuk", "Netflix", "Pindah dana BCA → GoPay"}
        assert not any(t.description == "Deskripsi" for t in txs)

    def test_transfer_rows_carry_type_not_account(self, tmp_path, issues):
        """A transfer is neither income nor expense (Contract v2 §Transaction Rules).

        Regression for t_b23a58f2: `Dari` used to be read as the category,
        producing phantom categories `BCA` / `GoPay`.

        The fixture carries `Dari | Ke` so the endpoint fallback is exercised on
        its own. The canonical 6-column header — the one the real vault uses —
        has no such columns and is asserted separately against
        `transactions/2026-10-23.md` in `TestRealVault`.
        """
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-10-23.md").write_text(
            "## Transfer (bukan income / bukan expense)\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags | Dari | Ke |\n"
            "|---------|-----------|--------|------|----------|------|------|-----|\n"
            "| 2026-10-23 | Pindah dana BCA → GoPay | Rp8.376.262 | transfer | — | t | BCA | GoPay |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        assert len(txs) == 1
        t = txs[0]
        assert t.raw_type == "transfer"
        assert t.category != "BCA"
        assert t.category != "GoPay"
        assert t.location == "BCA → GoPay"
        # `account` is the financial-account field; the type token must not land in it.
        assert t.account not in ("income", "expense", "transfer")

    def test_account_never_carries_a_type_token(self, tmp_path, issues):
        """`account` is a Contract v2 account field and must never hold a type.

        Regression for the t_b23a58f2 review BLOCKER: `account=tipe or dari or
        None` put `income` / `expense` / `transfer` into `account` for every row,
        while the real type lived in `raw_type`.
        """
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-10-23.md").write_text(
            "## Pemasukan\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Gaji masuk | Rp13.000.000 | income | SALARY | gaji |\n\n"
            "## Pengeluaran\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Beli kopi | Rp20.000 | expense | Lifestyle | jajan |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        assert len(txs) == 2
        for t in txs:
            assert t.account is None, f"type token leaked into account: {t.account!r}"
            assert t.account not in ("income", "expense", "transfer")
        assert [t.raw_type for t in txs] == ["income", "expense"]

    def test_placeholder_category_is_not_an_account(self, tmp_path, issues):
        """A `Kategori` cell holding `—` is a placeholder, not an account name."""
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-10-23.md").write_text(
            "## Transfer\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Pindah dana BCA → GoPay | Rp1.000.000 | transfer | — | t |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        assert len(txs) == 1
        assert txs[0].category == "—"
        assert txs[0].account is None

    def test_non_transfer_row_with_arrow_has_no_endpoints(self, tmp_path, issues):
        """Only real transfers get endpoints — a fee row mentioning an arrow is not one."""
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-10-23.md").write_text(
            "## Pengeluaran\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Admin fee transfer BCA → GoPay | Rp1.000 | expense | Obligation | admin-fee |\n\n"
            "## Transfer\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Pindah dana BCA → GoPay | Rp8.376.262 | transfer | — | t |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        assert len(txs) == 2
        fee = next(t for t in txs if t.raw_type == "expense")
        transfer = next(t for t in txs if t.raw_type == "transfer")
        assert fee.location is None
        assert transfer.location == "BCA → GoPay"

    def test_transfer_endpoints_from_description(self, tmp_path, issues):
        """Canonical header (no `Dari`/`Ke`): endpoints come from the description."""
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-10-23.md").write_text(
            "## Transfer\n\n"
            "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
            "|---------|-----------|--------|------|----------|------|\n"
            "| 2026-10-23 | Pindah dana GoPay → BCA (cadangan auto debet 5 Nov) "
            "| Rp3.250.000 | transfer | — | t |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        assert len(txs) == 1
        assert txs[0].location == "GoPay → BCA"

    def test_legacy_transfer_header_without_kategori(self, tmp_path, issues):
        """The pre-A1 transfer table had no `Kategori` column and must still parse."""
        (tmp_path / "transactions").mkdir()
        (tmp_path / "transactions" / "2026-10-23.md").write_text(
            "## Transfer\n\n"
            "| Tanggal | Deskripsi | Jumlah | Dari | Ke |\n"
            "|---------|-----------|--------|------|-----|\n"
            "| 2026-10-23 | Pindah dana | Rp1.000.000 | BCA | GoPay |\n",
            encoding="utf-8",
        )
        txs = parse_transactions(tmp_path, issues)
        assert len(txs) == 1
        assert txs[0].amount == 1_000_000
        assert txs[0].location == "BCA → GoPay"


# ---------------------------------------------------------------------------
# Budget tests
# ---------------------------------------------------------------------------


class TestBudgets:
    def test_budgets_count(self, vault, issues):
        budgets = parse_budgets(vault, issues)
        assert len(budgets) == 1
        assert len(budgets[0].categories) == 12

    def test_budget_salary_excluded_from_total(self, vault, issues):
        b = parse_budgets(vault, issues)[0]
        assert b.salary == 13_000_000
        # total_allocation = sum of all non-SALARY allocation rows
        assert b.total_allocation == 12_490_000

    def test_budget_subcategory_skipped(self, vault, issues):
        """Sub-pos rows should not appear in categories."""
        categories = parse_budgets(vault, issues)[0].categories
        positions = [c.position for c in categories]
        assert "Sub-Pos" not in positions
        assert "1.1" not in positions


# ---------------------------------------------------------------------------
# Actuals tests
# ---------------------------------------------------------------------------


class TestActuals:
    def test_actuals_parsed(self, vault, issues):
        actuals = parse_actuals(vault, issues)
        assert len(actuals) == 1
        assert actuals[0].budget == 11_890_000
        assert actuals[0].actual == 0
        assert actuals[0].variance_pct == -100.0
        assert len(actuals[0].lines) == 3

    def test_actuals_fallback(self, tmp_path, issues):
        (tmp_path / "budgets" / "actuals").mkdir(parents=True)
        assert parse_actuals(tmp_path, issues) == []


# ---------------------------------------------------------------------------
# Liability tests
# ---------------------------------------------------------------------------


class TestLiabilities:
    def test_liabilities_count(self, vault, issues):
        liabs = parse_liabilities(vault, issues)
        assert len(liabs) == 2

    def test_liability_fields(self, vault, issues):
        liabs = parse_liabilities(vault, issues)
        pt_bont = next(liab for liab in liabs if "Bont" in liab.creditor)
        assert pt_bont.amount == 5_000_000
        assert pt_bont.due_date == "2026-10-15"
        assert pt_bont.remaining_months == 12

    def test_numbering_stripped(self, vault, issues):
        """Section headers should have numbering stripped."""
        liabs = parse_liabilities(vault, issues)
        assert not any(liab.creditor.startswith("1.") for liab in liabs)
        assert not any(liab.creditor.startswith("2.") for liab in liabs)

    def test_no_directory(self, tmp_path, issues):
        assert parse_liabilities(tmp_path, issues) == []


# ---------------------------------------------------------------------------
# Receivables tests
# ---------------------------------------------------------------------------


class TestReceivables:
    def test_receivables_parsed(self, vault, issues):
        recs = parse_receivables(vault, issues)
        assert len(recs) == 1
        assert recs[0].borrower == "Arif"
        assert recs[0].amount == 500_000

    def test_receivables_empty(self, tmp_path, issues):
        (tmp_path / "receivables").mkdir()
        (tmp_path / "receivables" / "receivables.md").write_text(
            "## Tidak ada piutang aktif\n",
            encoding="utf-8",
        )
        assert parse_receivables(tmp_path, issues) == []


# ---------------------------------------------------------------------------
# Investment tests
# ---------------------------------------------------------------------------


class TestInvestments:
    def test_investments_parsed(self, vault, issues):
        invs = parse_investments(vault, issues)
        assert len(invs) == 1  # one portfolio file
        assert len(invs[0].valuations) == 2
        assert len(invs[0].holdings) == 0  # no buy events

    def test_investment_currency_default(self, vault, issues):
        invs = parse_investments(vault, issues)
        assert invs[0].currency_default == "USD"

    def test_no_investment_dir(self, tmp_path, issues):
        assert parse_investments(tmp_path, issues) == []


# ---------------------------------------------------------------------------
# Assets tests
# ---------------------------------------------------------------------------


class TestAssets:
    def test_assets_parsed(self, vault, issues):
        assets = parse_assets(vault, issues)
        assert assets is not None
        assert assets.emergency_fund.current == 10_000_000
        assert assets.child_savings.current == 5_000_000
        assert assets.free_cash.current == 0  # no Dana Bebas section

    def test_no_savings_file(self, tmp_path, issues):
        assert parse_assets(tmp_path, issues) is None


# ---------------------------------------------------------------------------
# Planned expenses tests
# ---------------------------------------------------------------------------


class TestPlannedExpenses:
    def test_planned_parsed(self, vault, issues):
        planned = parse_planned_expenses(vault, issues)
        assert len(planned) == 2
        assert planned[0].description == "Annual insurance premium"
        assert planned[0].amount == 5_000_000
        assert planned[1].status == "planned"

    def test_no_planned_file(self, tmp_path, issues):
        assert parse_planned_expenses(tmp_path, issues) == []


# ---------------------------------------------------------------------------
# Summary tests
# ---------------------------------------------------------------------------


class TestSummary:
    def test_summary_counts(self, vault, issues):
        s = parse_summary(vault)
        assert s.entities["transactions"] == 2
        assert s.entities["budgets"] == 12  # master budget: 12 categories
        assert s.entities["actuals"] == 1
        assert s.entities["liabilities"] == 2
        assert s.entities["receivables"] == 1
        assert s.entities["investments"] == 1
        assert s.entities["planned_expenses"] == 2
        assert "2" in s.schema_versions_found
        assert len(s.issues) == 0

    def test_schema_version_detection(self, vault, issues):
        s = parse_summary(vault)
        assert "2" in s.schema_versions_found


# ---------------------------------------------------------------------------
# Timeline tests
# ---------------------------------------------------------------------------


class TestTimeline:
    def test_timeline_entries(self, vault, issues):
        tl = parse_timeline(vault)
        # At least transactions + liabilities + valuations + actuals
        assert len(tl.entries) >= 5

    def test_timeline_sorted(self, vault, issues):
        tl = parse_timeline(vault)
        dates = [e.date for e in tl.entries if e.date]
        assert dates == sorted(dates, key=lambda d: d or "9999")


# ---------------------------------------------------------------------------
# Dashboard tests
# ---------------------------------------------------------------------------


class TestDashboard:
    def test_dashboard_structure(self, vault, issues):
        dash = parse_dashboard(vault)
        assert len(dash.budgets) == 1
        assert len(dash.budgets[0].categories) == 12
        assert len(dash.actuals) == 1
        assert len(dash.liabilities) == 2
        assert len(dash.receivables) == 1
        assert len(dash.investments) == 1
        assert len(dash.assets) == 1
        assert len(dash.planned_expenses) == 2

    def test_dashboard_source_file(self, vault, issues):
        dash = parse_dashboard(vault)
        assert dash.budgets[0].source_file == "budgets/periods/2026-10-gaji.md"


# ---------------------------------------------------------------------------
# Edge case: unknown schema version
# ---------------------------------------------------------------------------


class TestSchemaVersion:
    def test_unknown_schema_version(self, tmp_path, issues):
        (tmp_path / "test.md").write_text(
            '---\nschema_version: "99"\n---\ncontent\n',
            encoding="utf-8",
        )
        s = parse_summary(tmp_path)
        assert "99" in s.unknown_schema_versions

    def test_missing_schema_version(self, tmp_path, issues):
        (tmp_path / "test.md").write_text("just some content\n", encoding="utf-8")
        s = parse_summary(tmp_path)
        assert len(s.schema_versions_found) == 0
        assert len(s.unknown_schema_versions) == 0


# ---------------------------------------------------------------------------
# Real vault — regression anchor against the live Finsight data
# ---------------------------------------------------------------------------
#
# The synthetic fixtures above cannot catch a fix that is tailored to them (the
# t_b23a58f2 review found exactly that: `test_transfer_rows_carry_type_not_account`
# asserted `location == "BCA → GoPay"` against a hand-written 8-column fixture
# and so passed while the real 6-column vault silently lost its endpoints).
# These tests read the ACTUAL vault instead of a fixture, so a format change in
# `transactions/` cannot ship unnoticed. They skip when the vault is absent.


REAL_VAULT = Path(os.environ.get("FINSIGHT_VAULT_PATH", "/home/raspi/Documents/Obsidian/Finsight"))


@pytest.fixture
def real_vault() -> Path:
    if not (REAL_VAULT / "transactions").is_dir():
        pytest.skip(f"real vault not available at {REAL_VAULT}")
    return REAL_VAULT


class TestRealVault:
    def test_no_phantom_header_rows(self, real_vault, issues):
        """Header rows must never surface as transactions (t_b23a58f2 root cause)."""
        txs = parse_transactions(real_vault, issues)
        assert txs, "real vault parsed to zero transactions"
        assert not any(t.description == "Deskripsi" for t in txs)
        assert not any(t.category in ("Kategori", "Dari") for t in txs)

    def test_no_fake_categories_from_transfer_endpoints(self, real_vault, issues):
        """`Dari` / `Ke` are account endpoints, never categories."""
        txs = parse_transactions(real_vault, issues)
        assert not any(t.category in ("BCA", "GoPay") for t in txs)

    def test_account_is_never_a_type_token(self, real_vault, issues):
        """`account` is the financial-account field — a type token is corruption."""
        txs = parse_transactions(real_vault, issues)
        bad = [t for t in txs if t.account in ("income", "expense", "transfer")]
        assert not bad, f"{len(bad)} rows carry a type token in `account`"

    def test_transfers_carry_type_and_endpoints(self, real_vault, issues):
        """Every transfer row keeps its type AND its account endpoints."""
        txs = parse_transactions(real_vault, issues)
        transfers = [t for t in txs if t.raw_type == "transfer"]
        assert transfers, "no transfer rows found in the real vault"
        for t in transfers:
            assert t.location, f"transfer lost its endpoints: {t.description!r}"
            assert "→" in t.location

    def test_canonical_transfer_endpoints_match_real_file(self, real_vault, issues):
        """Exact endpoint strings for the canonical 6-column transfer table."""
        txs = parse_transactions(real_vault, issues)
        by_desc = {t.description: t for t in txs if t.raw_type == "transfer"}
        assert by_desc["Pindah dana BCA → GoPay"].location == "BCA → GoPay"
        assert (
            by_desc["Pindah dana GoPay → Kantong Sewa Rumah"].location
            == "GoPay → Kantong Sewa Rumah"
        )
        assert (
            by_desc["Pindah dana GoPay → BCA (cadangan auto debet 5 Nov)"].location
            == "GoPay → BCA"
        )

    def test_real_vault_type_totals_unchanged(self, real_vault, issues):
        """Live data can grow; compare structural counts, not stale money totals."""
        from collections import Counter

        first = parse_transactions(real_vault, issues)
        second_issues = []
        second = parse_transactions(real_vault, second_issues)
        first_counts = Counter((t.raw_type or "unknown").lower() for t in first)
        second_counts = Counter((t.raw_type or "unknown").lower() for t in second)
        assert first_counts == second_counts
        assert sum(first_counts.values()) == len(first)
        assert {"income", "expense", "transfer"} <= first_counts.keys()
        assert len(issues) == len(second_issues)
