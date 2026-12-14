from __future__ import annotations

import csv
import json
import os
import shutil
import threading
import time
from collections import Counter
from pathlib import Path

import pytest
from backend.main import create_app
from fastapi.testclient import TestClient

from ledger_parser import parsers
from ledger_parser.vault_hub import VaultHub


def _client(root: Path) -> TestClient:
    return TestClient(create_app(root, config_dir=root / "config"))


def _append(root: Path) -> None:
    with (root / "transactions/master_ledger.csv").open("a", newline="") as stream:
        csv.writer(stream).writerow(["2026-01-02", "synthetic", "Food", "-", "A1", 0, 3])


def _wait(client: TestClient, predicate, path: str = "/api/transactions", timeout: float = 2):
    start = time.monotonic()
    while True:
        response = client.get(path)
        assert response.status_code == 200
        data = response.json()
        if predicate(data):
            elapsed = time.monotonic() - start
            assert elapsed <= timeout
            return data, elapsed
        assert time.monotonic() - start < timeout
        time.sleep(0.03)


def test_append_visible_within_two_seconds_and_no_restart(csv_api_vault: Path) -> None:
    client = _client(csv_api_vault)
    first = client.get("/api/transactions").json()
    version = client.get("/api/version").headers["etag"]
    _append(csv_api_vault)
    data, _ = _wait(client, lambda d: len(d["transactions"]) == 1)
    assert first["transactions"] == []
    assert not data["meta"]["stale"]
    assert client.get("/api/version").headers["etag"] != version


def test_dynamic_daily_is_separate_and_counts_multiset_overlap(csv_api_vault: Path) -> None:
    _append(csv_api_vault)
    client = _client(csv_api_vault)
    assert len(client.get("/api/transactions").json()["transactions"]) == 1
    path = csv_api_vault / "daily/2026/January/new.csv"
    path.parent.mkdir(parents=True)
    path.write_text(
        "Tanggal,Deskripsi,Kategori,POS,Nominal,Alokasi,Type,Realisasi\n"
        "2026-01-02,synthetic,Food,1,3,3,Expense,3\n"
        "2026-01-02,synthetic,Food,1,3,3,Expense,3\n",
    )
    data, _ = _wait(client, lambda d: len(d["datasets"]) == 1, "/api/datasets")
    assert data["datasets"][0]["ledger_overlap_rows"] == 1
    assert len(data["datasets"][0]["rows"]) == 2
    assert len(client.get("/api/transactions").json()["transactions"]) == 1


@pytest.mark.parametrize("operation", ["corrupt", "missing", "atomic"])
def test_last_good_on_unsafe_save_then_recovery(csv_api_vault: Path, operation: str) -> None:
    _append(csv_api_vault)
    client = _client(csv_api_vault)
    baseline = client.get("/api/transactions").json()
    ledger = csv_api_vault / "transactions/master_ledger.csv"
    original = ledger.read_bytes()
    if operation == "corrupt":
        ledger.write_text("invalid\n")
    elif operation == "missing":
        ledger.unlink()
    else:
        swap = ledger.with_suffix(".tmp")
        swap.write_bytes(original)
        swap.replace(ledger)
    stale, _ = _wait(client, lambda d: d["meta"]["stale"])
    assert stale["transactions"] == baseline["transactions"]
    assert stale["meta"]["issue_count"] > baseline["meta"]["issue_count"]
    assert client.get("/api/version", headers={"If-None-Match": f'"{client.app.state.hub._snapshot.version}"'}).status_code == 200
    if operation != "atomic":
        ledger.write_bytes(original)
    restored, _ = _wait(client, lambda d: not d["meta"]["stale"])
    assert restored["meta"]["issue_count"] == baseline["meta"]["issue_count"]


def test_half_written_record_recovers_without_persistent_issue(csv_api_vault: Path) -> None:
    client = _client(csv_api_vault)
    baseline = client.get("/api/transactions").json()
    time.sleep(1.02)
    ledger = csv_api_vault / "transactions/master_ledger.csv"
    with ledger.open("a") as stream:
        stream.write("2026-01-02,synthetic")

    def finish() -> None:
        time.sleep(0.15)
        with ledger.open("a") as stream:
            stream.write(",Food,-,A1,0,3\n")

    thread = threading.Thread(target=finish)
    thread.start()
    data = client.get("/api/transactions").json()
    thread.join()
    assert len(data["transactions"]) == 1
    assert not data["meta"]["stale"]
    assert data["meta"]["issue_count"] == baseline["meta"]["issue_count"] + 1  # unassigned only
    assert "source_parse_failed" not in client.get("/api/health").json()["issue_types"]


def test_stable_complete_file_without_newline_is_not_permanent_issue(csv_api_vault: Path) -> None:
    _append(csv_api_vault)
    ledger = csv_api_vault / "transactions/master_ledger.csv"
    ledger.write_bytes(ledger.read_bytes().rstrip(b"\r\n"))
    client = _client(csv_api_vault)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert not response.json()["stale"]
    assert "incomplete_csv_write" not in response.json()["issue_types"]


def test_initial_invalid_vault_returns_503_not_500(tmp_path: Path) -> None:
    client = _client(tmp_path)
    response = client.get("/api/transactions")
    assert response.status_code == 503
    assert response.json()["meta"]["stale"]
    assert response.json()["meta"]["generated_at"] is None


def test_cache_no_reparse_and_stat_throttled(csv_api_vault: Path, monkeypatch) -> None:
    hub = VaultHub(csv_api_vault, csv_api_vault / "config")
    first = hub.get()
    count = hub.build_count
    calls = 0
    original = hub.discover

    def discover():
        nonlocal calls
        calls += 1
        return original()

    monkeypatch.setattr(hub, "discover", discover)
    assert hub.get() is first
    assert calls == 0
    time.sleep(1.02)
    assert hub.get() is first
    assert calls == 1
    assert hub.build_count == count


def test_all_endpoints_use_one_snapshot_and_never_markdown_transactions(
    csv_api_vault: Path, monkeypatch,
) -> None:
    def forbidden(*args, **kwargs):
        pytest.fail("Markdown transaction parser invoked by API")

    for name in ("parse_transactions", "parse_summary", "parse_dashboard", "parse_timeline"):
        monkeypatch.setattr(parsers, name, forbidden)
    client = _client(csv_api_vault)
    skipped = {"/api/docs", "/api/openapi.json", "/api/docs/oauth2-redirect"}
    for route in client.app.routes:
        if route.path.startswith("/api/") and route.path not in skipped:
            response = client.get(route.path)
            assert response.status_code == 200, route.path
            assert set(response.json()["meta"]) == {
                "schema_version", "generated_at", "data_as_of", "sources", "issue_count", "stale",
            }
    assert client.app.state.hub.build_count == 1


def test_etag_304_errors_openapi_and_restricted_cors(csv_api_vault: Path) -> None:
    client = _client(csv_api_vault)
    response = client.get("/api/version")
    unchanged = client.get("/api/version", headers={"If-None-Match": response.headers["etag"]})
    assert unchanged.status_code == 304 and unchanged.content == b""
    assert unchanged.headers["x-vault-stale"] == "false"
    for path in ("/api/not-found", "/api/cc/transactions?days=-1"):
        error = client.get(path)
        assert error.status_code in {404, 422}
        assert "meta" in error.json()
    document = client.get("/api/openapi.json").json()
    assert "Metadata" in document["components"]["schemas"]
    assert set(document["components"]["schemas"]["HealthResponse"]["properties"]) >= {
        "meta", "vault_exists", "source_count", "last_parse_ms", "issue_types", "uptime_seconds", "stale",
    }
    assert "hash" in document["components"]["schemas"]["VersionResponse"]["properties"]
    assert "304" in document["paths"]["/api/version"]["get"]["responses"]
    assert client.get("/api/health", headers={"Origin": "http://localhost:4321"}).headers["access-control-allow-origin"] == "http://localhost:4321"
    assert "access-control-allow-origin" not in client.get("/api/health", headers={"Origin": "http://untrusted.invalid"}).headers


def test_unknown_schema_reported_and_known_corrupt_source_stale(csv_api_vault: Path) -> None:
    folder = csv_api_vault / "daily/2026"
    folder.mkdir(parents=True)
    path = folder / "test.csv"
    path.write_text("unknown,header\nsynthetic,value\n")
    client = _client(csv_api_vault)
    data = client.get("/api/health").json()
    assert data["issue_types"]["unknown_csv_schema"] == 1
    path.write_text("Tanggal,Deskripsi,Kategori,POS,Nominal,Alokasi,Type,Realisasi\nbroken\n")
    _wait(client, lambda d: d["meta"]["stale"], "/api/health")


def test_json_registry_counts_entities_and_rejects_partial_save(csv_api_vault: Path) -> None:
    folder = csv_api_vault / "budgets"
    folder.mkdir()
    path = folder / "planned-expenses.json"
    path.write_text(json.dumps({
        "meta": {"schema_version": 1},
        "2026-01": {"P1": {"description": "synthetic", "amount": 3}},
    }) + "\n")
    client = _client(csv_api_vault)
    response = client.get("/api/planning").json()
    assert len(response["planned_expenses"]) == 1
    meta = next(s for s in response["meta"]["sources"] if s["name"].endswith(".json"))
    assert meta["rows"] == 1
    path.write_text('{"2026-01":')
    stale, _ = _wait(client, lambda d: d["meta"]["stale"], "/api/planning")
    assert stale["planned_expenses"] == response["planned_expenses"]


def test_redacted_source_failures_and_supplemental_issues(csv_api_vault: Path, caplog) -> None:
    client = _client(csv_api_vault)
    client.get("/api/health")
    (csv_api_vault / "transactions/master_ledger.csv").write_text("PRIVATE_ROW,PRIVATE_AMOUNT\n")
    _wait(client, lambda d: d["meta"]["stale"], "/api/health")
    assert "PRIVATE_" not in caplog.text
    assert all(i.raw is None for i in client.app.state.hub._response.issues)


@pytest.mark.skipif(not os.environ.get("FINSIGHT_TEST_VAULT"), reason="opt-in read-only copy")
def test_real_vault_copy_refresh_without_running_vault_scripts(tmp_path: Path) -> None:
    original = Path(os.environ["FINSIGHT_TEST_VAULT"])
    root = tmp_path / "vault-copy"
    # Copy only registered data; scripts are neither copied nor executed.
    hub = VaultHub(original)
    for name, source in hub.discover().items():
        if name.startswith("@config/"):
            target = root / "config" / Path(name).name
        else:
            target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    client = _client(root)
    before = client.get("/api/transactions").json()
    assert len(before["transactions"]) == 153
    _append(root)
    _, append_ms = _wait(client, lambda d: len(d["transactions"]) == 154)
    daily = root / "daily/2099/new.csv"
    daily.parent.mkdir(parents=True)
    daily.write_text(
        "Tanggal,Deskripsi,Kategori,POS,Nominal,Alokasi,Type,Realisasi\n"
        "2026-01-02,synthetic,Food,1,3,3,Expense,3\n",
    )
    _, daily_ms = _wait(client, lambda d: len(d["datasets"]) == 3, "/api/datasets")
    ledger = root / "transactions/master_ledger.csv"
    good = ledger.read_bytes()
    ledger.write_text("invalid\n")
    _wait(client, lambda d: d["meta"]["stale"])
    ledger.write_bytes(good)
    _wait(client, lambda d: not d["meta"]["stale"])
    ledger.rename(root / "ledger-hidden")
    _wait(client, lambda d: d["meta"]["stale"])
    (root / "ledger-hidden").rename(ledger)
    _wait(client, lambda d: not d["meta"]["stale"])
    time.sleep(1.02)
    with ledger.open("ab") as stream:
        stream.write(b"2026-01-03,synthetic")

    def finish():
        time.sleep(0.15)
        with ledger.open("ab") as stream:
            stream.write(b",Food,-,A1,0,3\n")

    writer = threading.Thread(target=finish)
    writer.start()
    result = client.get("/api/transactions")
    writer.join()
    assert result.status_code == 200
    assert len(result.json()["transactions"]) == 155
    assert not result.json()["meta"]["stale"]
    kinds = Counter(i.issue for i in client.app.state.hub._snapshot.issues)
    assert "source_parse_failed" not in kinds
    assert append_ms <= 2 and daily_ms <= 2
