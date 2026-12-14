from __future__ import annotations

from pathlib import Path

from backend.main import create_app
from fastapi.testclient import TestClient

LIABILITIES_MD = (
    "# Daftar Hutang\n\n"
    "> Catatan semua hutang yang belum lunas.\n\n"
    "---\n\n"
    "## 1. PT Bont\n"
    "- **Jumlah:** Rp2.000.000\n"
    "- **Tanggal Hutang:** 2026-10-10\n"
    "- **Jatuh Tempo:** 2026-10-25\n"
    "- **Status:** Belum Bayar\n"
    "- **Catatan:** Sesuai rencana pembayaran ke PT Bont.\n\n"
    "---\n\n"
    "## 2. Djendra\n"
    "- **Jumlah:** Rp1.500.000\n"
    "- **Status:** Aktif\n"
    "- **Catatan:** |\n"
)


def _build_vault(tmp_path: Path) -> Path:
    liab_dir = tmp_path / "liabilities"
    liab_dir.mkdir()
    (liab_dir / "hutang.md").write_text(LIABILITIES_MD, encoding="utf-8")
    return tmp_path


def test_planned_expenses_returns_filtered_liabilities(tmp_path: Path, csv_api_vault: Path) -> None:
    vault = _build_vault(tmp_path)
    client = TestClient(create_app(vault, config_dir=tmp_path / "config"))
    response = client.get("/api/planned-expenses")
    assert response.status_code == 200
    records = response.json()["planned_expenses"]
    assert len(records) == 2
    assert records[0]["creditor"] == "PT Bont"
    assert records[0]["amount"] == 2000000
    assert records[0]["due_date"] == "2026-10-25"
    assert records[1]["creditor"] == "Djendra"


def test_planned_expenses_filters_zero_amount_header_rows(tmp_path: Path, csv_api_vault: Path) -> None:
    # A header/placeholder that surfaces as amount=0 is excluded from planned expenses.
    header_md = (
        "# Daftar Hutang\n\n---\n\n"
        "📉 Header Placeholder\n\n---\n\n"
        "## 1. PT Bont\n"
        "- **Jumlah:** Rp2.000.000\n"
        "- **Jatuh Tempo:** 2026-10-25\n"
        "- **Status:** Belum Bayar\n"
    )
    liab_dir = tmp_path / "liabilities"
    liab_dir.mkdir()
    (liab_dir / "hutang.md").write_text(header_md, encoding="utf-8")
    client = TestClient(create_app(tmp_path, config_dir=tmp_path / "config"))
    records = client.get("/api/planned-expenses").json()["planned_expenses"]
    assert all(r["amount"] > 0 for r in records)
    assert len(records) == 1
    assert records[0]["creditor"] == "PT Bont"


def test_planned_expenses_empty_when_no_file(tmp_path: Path, csv_api_vault: Path) -> None:
    liab_dir = tmp_path / "liabilities"
    liab_dir.mkdir()
    client = TestClient(create_app(tmp_path, config_dir=tmp_path / "config"))
    assert client.get("/api/planned-expenses").json()["planned_expenses"] == []
