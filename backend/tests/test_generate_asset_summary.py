"""Tests for generate_asset_summary.py budget period detection and parsing fixes.

Tests use synthetic fixture data only (no real vault data).
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pytest

# --- Import the script module ---
# The script lives in the Vault, not in the project package.
VAULT_SCRIPTS = Path("/home/raspi/Documents/Obsidian/Finsight/scripts")

import importlib.util

_spec = importlib.util.spec_from_file_location(
    "generate_asset_summary",
    VAULT_SCRIPTS / "generate_asset_summary.py",
)
gas = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gas)


# ---------------------------------------------------------------------------
# Fixtures: synthetic vault
# ---------------------------------------------------------------------------

@pytest.fixture
def synthetic_vault(tmp_path: Path) -> Path:
    """Create a synthetic vault with budget period files for period detection tests."""
    budgets_dir = tmp_path / "budgets" / "periods"
    budgets_dir.mkdir(parents=True)

    # Oktober period: 25 Oct - 24 Nov 2026
    (budgets_dir / "2026-Oktober-gaji.md").write_text(
        """# Budget Bulatan (25 Oktober - 24 November 2026)

**Gaji:** Rp13.000.000  
**Periode Aktif:** 25 Oktober 2026 - 24 November 2026  
**Sumber Daya:** [master-budget.md](../master-budget.md)

---

## Alokasi vs Realisasi

| No | Pos | Kategori | Alokasi | Realisasi | Selisih | Status |
|----|-----|----------|---------|-----------|---------|--------|
| 1 | SALARY | Income | Rp13.000.000 | Rp0 | Rp13.000.000 | Belum Mulai |
| 2 | Core Living | Fixed | Rp3.650.000 | Rp0 | Rp3.650.000 | Belum Mulai |
""",
        encoding="utf-8",
    )

    # November period: 25 Nov - 24 Dec 2026
    (budgets_dir / "2026-November-gaji.md").write_text(
        """# Budget Bulanan (25 November - 24 Desember 2026)

**Gaji:** Rp13.000.000  
**Periode Aktif:** 25 November 2026 - 24 Desember 2026  
**Sumber Daya:** [master-budget.md](../master-budget.md)

---

## Alokasi vs Realisasi

| No | Pos | Kategori | Alokasi | Realisasi | Selisih | Status |
|----|-----|----------|---------|-----------|---------|--------|
| 1 | SALARY | Income | Rp13.000.000 | Rp0 | Rp13.000.000 | Belum Mulai |
""",
        encoding="utf-8",
    )

    return tmp_path


@pytest.fixture
def synthetic_savings(tmp_path: Path) -> Path:
    """Create synthetic savings.md with gold data."""
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir(parents=True)

    (assets_dir / "savings.md").write_text(
        """# Savings & Reserves

## Emergency Fund (Dana Darurat)
- **Kondisi aktual:** Rp0 (di Jago)
- **Target jangka panjang:** Rp35.000.000

### Logam Mulia Anak

|| Item | Kuantitas | Nilai Jual | Estimasi Buyback Bruto | Sumber Harga | Catatan |
||------|-----------|------------|------------------------|--------------|---------|
|| Emas Arci | 2 gr | Rp4.937.000 | Rp4.680.000 | Lotus Archi (snapshot 2026-10-17) | Produk: Emas Merah Putih |
|| Silverium | 10 gr | Belum tersedia | Belum tersedia | - | Brand belum terverifikasi |

## Aset Istri

### Logam Mulia Istri

|| Item | Kuantitas | Nilai Jual | Estimasi Buyback Bruto | Sumber Harga | Catatan |
||------|-----------|------------|------------------------|--------------|---------|
|| Emas Antam | 20 gr | Rp51.440.000 | Rp47.740.000 | ANTAM (snapshot 2026-10-17) | Produk: ANTAM |
""",
        encoding="utf-8",
    )
    return tmp_path


# ---------------------------------------------------------------------------
# Period detection tests
# ---------------------------------------------------------------------------

class TestBudgetPeriodDetection:
    """Tests for detect_budget_period — should pick by date range, not mtime."""

    def test_today_in_oktober_period(self, synthetic_vault):
        """17 Oct 2026 is within Oktober period (25 Oct - 24 Nov)."""
        periods_dir = synthetic_vault / "budgets" / "periods"
        fname, _, warning = gas.detect_budget_period(
            periods_dir, date(2026, 10, 17), []
        )
        assert fname == "2026-Oktober-gaji.md"
        assert warning is None

    def test_25_nov_switches_to_november(self, synthetic_vault):
        """25 Nov 2026 is within November period (25 Nov - 24 Dec)."""
        periods_dir = synthetic_vault / "budgets" / "periods"
        fname, _, warning = gas.detect_budget_period(
            periods_dir, date(2026, 11, 25), []
        )
        assert fname == "2026-November-gaji.md"
        assert warning is None

    def test_mtime_not_used(self, synthetic_vault):
        """File with older mtime but covering today should be picked over
        file with newer mtime but not covering today."""
        periods_dir = synthetic_vault / "budgets" / "periods"
        import os

        okt_path = periods_dir / "2026-Oktober-gaji.md"
        nov_path = periods_dir / "2026-November-gaji.md"

        # Set mtimes: Oktober = 2026-10-17 (NEWER), November = 2026-10-16 (OLDER)
        os.utime(okt_path, (1791000000, 1791000000))  # Oct 17 mtime
        os.utime(nov_path, (1790900000, 1790900000))  # Oct 16 mtime (older!)

        # On 25 Nov, November should be picked (by date range, not mtime)
        # Even though Oktober file has newer mtime
        fname, _, _warning = gas.detect_budget_period(
            periods_dir, date(2026, 11, 25), []
        )
        assert fname == "2026-November-gaji.md"

    def test_empty_periods_dir(self, tmp_path):
        """No .md files -> warning returned, not crash."""
        periods_dir = tmp_path / "budgets" / "periods"
        periods_dir.mkdir(parents=True)
        fname, content, warning = gas.detect_budget_period(
            periods_dir, date(2026, 10, 17), []
        )
        assert fname is None
        assert content is None
        assert warning is not None
        assert "No budget period files" in warning

    def test_missing_periods_dir(self, tmp_path):
        """Dir doesn't exist -> warning returned."""
        periods_dir = tmp_path / "nonexistent"
        fname, _, warning = gas.detect_budget_period(
            periods_dir, date(2026, 10, 17), []
        )
        assert fname is None
        assert warning is not None
        assert "not found" in warning

    def test_far_future_past_all_periods(self, synthetic_vault):
        """When today is after all period end dates, pick the last period."""
        periods_dir = synthetic_vault / "budgets" / "periods"
        fname, _, _warning = gas.detect_budget_period(
            periods_dir, date(2030, 1, 1), []
        )
        # Both periods are in the past relative to 2030-01-01
        # Should pick the one with the latest end_date (November: ends Dec 24, 2026)
        assert fname == "2026-November-gaji.md"

    def test_period_with_missing_header(self, tmp_path):
        """File missing 'Periode Aktif' header should be skipped with warning."""
        periods_dir = tmp_path / "budgets" / "periods"
        periods_dir.mkdir(parents=True)

        (periods_dir / "bad-file.md").write_text(
            "# Budget without header\n\nSome content\n", encoding="utf-8"
        )
        (periods_dir / "2026-November-gaji.md").write_text(
            "**Periode Aktif:** 25 November 2026 - 24 Desember 2026\n", encoding="utf-8"
        )

        warnings = []
        fname, _, _warning = gas.detect_budget_period(
            periods_dir, date(2026, 11, 25), warnings
        )
        assert fname == "2026-November-gaji.md"
        assert len(warnings) == 1
        assert "bad-file" in warnings[0]


# ---------------------------------------------------------------------------
# Date parsing tests
# ---------------------------------------------------------------------------

class TestIndoDateParsing:
    def test_parse_oktober(self):
        d = gas.parse_indo_date("25 Oktober 2026")
        assert d == date(2026, 10, 25)

    def test_parse_november(self):
        d = gas.parse_indo_date("25 November 2026")
        assert d == date(2026, 11, 25)

    def test_parse_desember(self):
        d = gas.parse_indo_date("24 Desember 2026")
        assert d == date(2026, 12, 24)

    def test_parse_all_months(self):
        for month_name, month_num in [
            ("Januari", 1), ("Februari", 2), ("Maret", 3), ("April", 4),
            ("Mei", 5), ("Juni", 6), ("Juli", 7), ("Agustus", 8),
            ("September", 9), ("Oktober", 10), ("November", 11), ("Desember", 12),
        ]:
            d = gas.parse_indo_date(f"15 {month_name} 2026")
            assert d == date(2026, month_num, 15), f"Failed for {month_name}"

    def test_parse_invalid_month(self):
        assert gas.parse_indo_date("15 JanuariX 2026") is None

    def test_parse_invalid_day(self):
        assert gas.parse_indo_date("32 Januari 2026") is None  # day 32 doesn't exist


# ---------------------------------------------------------------------------
# Gold source_date & qty_grams parsing tests
# ---------------------------------------------------------------------------

class TestGoldParsing:
    def test_emas_arci_qty_grams(self, synthetic_savings):
        qty = gas._parse_qty_grams(
            (synthetic_savings / "assets" / "savings.md").read_text(),
            "Emas Arci",
        )
        assert qty == 2

    def test_emas_antam_qty_grams(self, synthetic_savings):
        qty = gas._parse_qty_grams(
            (synthetic_savings / "assets" / "savings.md").read_text(),
            "Emas Antam",
        )
        assert qty == 20

    def test_silverium_qty_grams(self, synthetic_savings):
        qty = gas._parse_qty_grams(
            (synthetic_savings / "assets" / "savings.md").read_text(),
            "Silverium",
        )
        assert qty == 10

    def test_emas_arci_source_date(self, synthetic_savings):
        savings = (synthetic_savings / "assets" / "savings.md").read_text()
        m = re.search(r'Emas Arci\s\|\s*(\d+)\s*gr\s\|\s*(Rp[\d\.]+)\s\|\s*(Rp[\d\.]+)\s\|(.+?)\|', savings, re.DOTALL)
        date_val = gas._extract_snapshot_date(m.group(4))
        assert date_val == "2026-10-17"

    def test_emas_antam_source_date(self, synthetic_savings):
        savings = (synthetic_savings / "assets" / "savings.md").read_text()
        m = re.search(r'Emas Antam\s\|\s*(\d+)\s*gr\s\|\s*(Rp[\d\.]+)\s\|\s*(Rp[\d\.]+)\s\|(.+?)\|', savings, re.DOTALL)
        date_val = gas._extract_snapshot_date(m.group(4))
        assert date_val == "2026-10-17"

    def test_snapshot_date_missing(self):
        assert gas._extract_snapshot_date("No snapshot here") is None
        assert gas._extract_snapshot_date("") is None


# ---------------------------------------------------------------------------
# Data freshness tests
# ---------------------------------------------------------------------------

class TestDataFreshness:
    def test_mtime_from_savings(self, synthetic_savings):
        """assets_last_updated should come from savings.md mtime."""
        savings_path = synthetic_savings / "assets" / "savings.md"
        # Modify mtime to a known value
        import os

        os.utime(savings_path, (1791000000, 1791000000))

        result = gas._fmt_mtime(savings_path)
        expected = datetime.fromtimestamp(1791000000).strftime("%Y-%m-%d %H:%M")
        assert result == expected

    def test_mtime_missing_file(self, tmp_path):
        result = gas._fmt_mtime(tmp_path / "nonexistent.md")
        assert result is None
