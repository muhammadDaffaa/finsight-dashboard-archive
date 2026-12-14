from __future__ import annotations

from datetime import datetime
from pathlib import Path

from backend.main import create_app
from fastapi.testclient import TestClient


def test_dashboard_api_exposes_filtered_records_and_sync_metadata(tmp_path: Path, csv_api_vault: Path) -> None:
    transactions = tmp_path / "transactions"
    transactions.mkdir(exist_ok=True)
    (transactions / "2026-04-02.md").write_text(
        "---\nschema_version: 1\ndate: '2026-04-02'\n---\n"
        "| tanggal | deskripsi | jumlah | kategori | tipe | lokasi |\n"
        "|---|---|---:|---|---|---|\n"
        "| 2026-04-02 | Synthetic one | 15000 | food | expense | Bandung |\n",
        encoding="utf-8",
    )
    (transactions / "2026-04-03.md").write_text(
        "---\nschema_version: 1\ndate: '2026-04-03'\n---\n"
        "| tanggal | deskripsi | jumlah | kategori | tipe |\n"
        "|---|---|---:|---|---|\n"
        "| 2026-04-03 | Synthetic two | 9000 | travel | expense |\n",
        encoding="utf-8",
    )
    (transactions / "master_ledger.csv").write_text(
        "Tanggal,Keterangan,Kategori,Subkategori,Akun,Masuk,Keluar\n"
        "2026-04-02,Synthetic one,Food,-,A1,0,15000\n"
        "2026-04-03,Synthetic two,Transport,-,A1,0,9000\n",
    )
    client = TestClient(create_app(tmp_path, config_dir=tmp_path / "config"))
    response = client.get(
        "/api/dashboard", params={"start_date": "2026-04-02", "end_date": "2026-04-02"}
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["transactions"]) == 1
    assert payload["transactions"][0]["location"] is None
    assert payload["location_available"] is False
    assert payload["source_files"] == 4
    assert payload["meta"]["schema_version"] == "4"
    assert datetime.fromisoformat(payload["synced_at"]).tzinfo is not None
    assert datetime.fromisoformat(payload["latest_file_update"]).tzinfo is not None


def test_app_serves_dashboard_and_assets_from_frontend_build(tmp_path: Path) -> None:
    frontend_dist = tmp_path / "frontend"
    assets = frontend_dist / "assets"
    assets.mkdir(parents=True)
    (frontend_dist / "index.html").write_text(
        "<!doctype html><title>Finsight</title>", encoding="utf-8"
    )
    (assets / "app.js").write_text("console.info('synthetic test asset')", encoding="utf-8")
    client = TestClient(create_app(tmp_path, frontend_dist=frontend_dist))

    dashboard = client.get("/")
    asset = client.get("/assets/app.js")

    assert dashboard.status_code == 200
    assert "Finsight" in dashboard.text
    assert asset.status_code == 200
    assert "synthetic test asset" in asset.text


def test_dashboard_api_rejects_invalid_and_reversed_date_filters(tmp_path: Path, csv_api_vault: Path) -> None:
    client = TestClient(create_app(tmp_path, config_dir=tmp_path / "config"))
    invalid = client.get("/api/dashboard", params={"start_date": "2026-99-99"})
    malformed = client.get("/api/dashboard", params={"start_date": "04-01-2026"})
    reversed_range = client.get(
        "/api/dashboard", params={"start_date": "2026-04-03", "end_date": "2026-04-02"}
    )

    assert invalid.status_code == 422
    assert malformed.status_code == 422
    assert reversed_range.status_code == 422
    assert "tanggal awal" in reversed_range.json()["detail"].casefold()


def test_viz_budget_allocation_returns_sorted_categories(tmp_path: Path, csv_api_vault: Path) -> None:
    budgets = tmp_path / "budgets"
    periods = budgets / "periods"
    periods.mkdir(parents=True)
    (periods / "2026-10-gaji.md").write_text(
        "---\n"
        "schema_version: 2\n"
        "period: '2026-10'\n"
        "---\n\n"
        "**Gaji:** Rp13.000.000\n"
        "**Total Alokasi:** Rp12.690.000\n"
        "**Sisa:** Rp310.000\n\n"
        "| pos | kategori | alokasi | tipe |\n"
        "|---|---|---:|---|\n"
        "| 1 | Fixed | Rp5.000.000 | expense |\n"
        "| 2 | Flexible | Rp3.000.000 | expense |\n"
        "| 3 | Optional | Rp2.000.000 | expense |\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(tmp_path, config_dir=tmp_path / "config"))
    response = client.get("/api/viz/budget-allocation")
    assert response.status_code == 200
    data = response.json()
    assert data["salary"] == 13000000
    amounts = [c["amount"] for c in data["categories"]]
    assert amounts == sorted(amounts, reverse=True)
    assert sum(amounts) == data["total_allocation"]


def test_viz_asset_composition_handles_empty_assets(tmp_path: Path, csv_api_vault: Path) -> None:
    client = TestClient(create_app(tmp_path, config_dir=tmp_path / "config"))
    response = client.get("/api/viz/asset-composition")
    assert response.status_code == 200
    data = response.json()
    assert "buckets" in data
    assert data["total_assets"] == 0


def test_expense_by_category_excludes_transfers(tmp_path: Path, csv_api_vault: Path) -> None:
    """Transfers are neither income nor expense (Contract v2 §Transaction Rules).

    Regression for t_b23a58f2: the chart used to aggregate every row, so the
    internal account movement inflated the expense totals.
    """
    tx = tmp_path / "transactions"
    tx.mkdir(exist_ok=True)
    (tx / "2026-10-23.md").write_text(
        "## Pemasukan\n\n"
        "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
        "|---------|-----------|--------|------|----------|------|\n"
        "| 2026-10-23 | Gaji | Rp1.000.000 | income | SALARY | gaji |\n\n"
        "## Pengeluaran\n\n"
        "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags |\n"
        "|---------|-----------|--------|------|----------|------|\n"
        "| 2026-10-23 | Beras | Rp100.000 | expense | Groceries | b |\n\n"
        "## Transfer\n\n"
        "| Tanggal | Deskripsi | Jumlah | Tipe | Kategori | Tags | Dari | Ke |\n"
        "|---------|-----------|--------|------|----------|------|------|-----|\n"
        "| 2026-10-23 | Pindah dana | Rp5.000.000 | transfer | — | t | BCA | GoPay |\n",
        encoding="utf-8",
    )
    (tx / "master_ledger.csv").write_text(
        "Tanggal,Keterangan,Kategori,Subkategori,Akun,Masuk,Keluar\n"
        "2026-10-23,synthetic income,SALARY,-,A1,1000000,0\n"
        "2026-10-23,synthetic expense,Groceries,-,A1,0,100000\n"
        "2026-10-23,synthetic transfer,transfer,-,A1,0,5000000\n"
        "2026-10-23,synthetic adjustment,correction,-,A1,0,20\n"
        "2026-10-23,synthetic allocation,Financial Allocation,-,A1,0,30\n",
    )
    client = TestClient(create_app(tmp_path, config_dir=tmp_path / "config"))
    response = client.get("/api/viz/expense-by-category")
    assert response.status_code == 200
    data = response.json()

    cats = {c["category"] for c in data["categories"]}
    assert "BCA" not in cats
    assert "GoPay" not in cats
    assert "—" not in cats
    assert data["transfer_count"] == 1
    assert data["income_count"] == 1
    assert data["excluded_counts"]["adjustment"] == 1
    assert data["excluded_counts"]["allocation"] == 1
    # only the real expense row is aggregated
    assert {c["category"] for c in data["categories"]} == {"Groceries"}
