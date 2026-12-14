"""Read-only API. Every data route consumes one coherent CSV-backed VaultSnapshot."""

from __future__ import annotations

import os
import time
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException

from ledger_parser.csv_layer import CONFIG_DIR, CSVTransaction
from ledger_parser.parsers import VAULT_PATH
from ledger_parser.vault_hub import (
    SCHEMA_VERSION,
    SourceUnavailable,
    VaultHub,
    VaultSnapshot,
)

DEFAULT_VAULT_PATH = Path(os.environ.get("FINSIGHT_VAULT_PATH", str(VAULT_PATH)))


class SourceMeta(BaseModel):
    name: str
    mtime: str
    rows: int


class Metadata(BaseModel):
    schema_version: str
    generated_at: str | None
    data_as_of: str | None
    sources: list[SourceMeta]
    issue_count: int
    stale: bool


class APIResponse(BaseModel):
    """All JSON responses include meta; list datasets use a named collection."""

    model_config = ConfigDict(extra="allow")
    meta: Metadata


class HealthResponse(APIResponse):
    ok: bool
    vault_exists: bool
    source_count: int
    last_parse_ms: float
    issue_types: dict[str, int]
    uptime_seconds: float
    stale: bool


class VersionResponse(APIResponse):
    hash: str


def _empty_meta() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION, "generated_at": None, "data_as_of": None,
        "sources": [], "issue_count": 1, "stale": True,
    }


def _snapshot(request: Request) -> VaultSnapshot:
    return request.state.snapshot


def _response(request: Request, **payload: Any) -> dict[str, Any]:
    snapshot = getattr(request.state, "snapshot", None)
    return {**payload, "meta": snapshot.meta() if snapshot else _empty_meta()}


def _transactions(
    snapshot: VaultSnapshot, start: str | None = None, end: str | None = None,
) -> list[CSVTransaction]:
    for value in (start, end):
        if value is not None:
            if len(value) != 10:
                raise ValueError("Format tanggal harus YYYY-MM-DD")
            try:
                date.fromisoformat(value)
            except ValueError:
                raise ValueError("Format tanggal harus YYYY-MM-DD") from None
    if start and end and start > end:
        raise ValueError("tanggal awal tidak boleh melewati tanggal akhir")
    return [
        t for t in snapshot.csv.transactions
        if (not start or t.date.isoformat() >= start) and (not end or t.date.isoformat() <= end)
    ]


def _transaction_dict(tx: CSVTransaction) -> dict[str, Any]:
    data = tx.model_dump(mode="json")
    data.update(
        amount=tx.incoming or tx.outgoing, raw_type=tx.flow, account=tx.account_id,
        location=None, notes=None, status="confirmed",
        exclude_from_cash_flow=tx.exclude_from_cash_flow,
        exclude_from_savings_rate=tx.exclude_from_savings_rate,
    )
    return data


def _summary(snap: VaultSnapshot) -> dict[str, Any]:
    return {
        "schema_versions_found": [SCHEMA_VERSION], "unknown_schema_versions": [],
        "files_scanned": len(snap.sources),
        "entities": {
            "transactions": len(snap.csv.transactions), "accounts": len(snap.csv.accounts),
            **{name: len(values) for name, values in snap.supplemental.items()},
            "csv_datasets": len(snap.datasets),
        },
        "issues": [i.model_dump() for i in snap.issues],
    }


def _budgets(snap: VaultSnapshot) -> list[dict[str, Any]]:
    return [{
        **b, "allocation_pct": round(b["total_allocation"]/b["salary"]*100, 1) if b["salary"] else 0,
    } for b in snap.supplemental["budgets"]]


def _origins() -> list[str]:
    configured = os.environ.get(
        "FINSIGHT_CORS_ORIGINS", "http://localhost:4321,http://127.0.0.1:4321",
    )
    origins = [origin.strip().rstrip("/") for origin in configured.split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError("Explicit frontend CORS origins required")
    return origins


def create_app(
    vault_path: Path | str | None = None, frontend_dist: Path | str | None = None,
    config_dir: Path | str = CONFIG_DIR,
) -> FastAPI:
    root = Path(vault_path) if vault_path is not None else DEFAULT_VAULT_PATH
    hub = VaultHub(root, Path(config_dir))
    app = FastAPI(
        title="Finsight CSV Data Hub", version=SCHEMA_VERSION,
        description=(
            "Read-only vault API. Every JSON response has meta. Sources are rediscovered "
            "at most once/second; stale last-good data is served during unsafe saves. "
            "503 means no valid snapshot exists yet. Transactions are exclusively ledger CSV. "
            "Daily CSV datasets remain separate. Arrays use named collections."
        ),
        docs_url="/api/docs", openapi_url="/api/openapi.json",
        responses={
            422: {"model": APIResponse, "description": "Invalid query; redacted error with snapshot metadata."},
            503: {"model": APIResponse, "description": "No previously valid snapshot."},
        },
    )
    app.state.hub = hub

    @app.middleware("http")
    async def coherent_snapshot(request: Request, call_next: Any) -> Response:
        if request.url.path.startswith("/api/") and request.url.path not in {
            "/api/docs", "/api/openapi.json", "/api/docs/oauth2-redirect",
        }:
            try:
                request.state.snapshot = await run_in_threadpool(hub.get)
            except SourceUnavailable:
                return JSONResponse(status_code=503, content={
                    "detail": "No valid vault snapshot available",
                    "meta": _empty_meta(), "vault_exists": root.is_dir(),
                })
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware, allow_origins=_origins(), allow_methods=["GET"],
        allow_headers=["If-None-Match", "Content-Type"],
        expose_headers=["ETag", "X-Vault-Stale", "X-Vault-Schema-Version"],
    )

    @app.exception_handler(ValueError)
    async def invalid_value(request: Request, _exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content=_response(
            request, detail="Format tanggal tidak valid atau tanggal awal melewati akhir",
        ))

    @app.exception_handler(RequestValidationError)
    async def invalid_query(request: Request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content=_response(request, detail="Invalid query parameters"))

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=_response(request, detail="Request unavailable"))

    if frontend_dist is not None and Path(frontend_dist).is_dir():
        frontend = Path(frontend_dist)
        if (frontend / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=str(frontend / "assets")), name="assets")

        @app.get("/", response_class=HTMLResponse)
        def index() -> str:
            return (frontend / "index.html").read_text(encoding="utf-8")

    @app.get("/api/version", response_model=VersionResponse, responses={
        304: {"description": "Unchanged valid source hash; no body (HTTP standard)."},
        503: {"description": "No previously valid snapshot."},
    })
    def version(request: Request) -> Response:
        snap = _snapshot(request)
        etag = f'"{snap.version}"'
        headers = {
            "ETag": etag, "X-Vault-Stale": str(snap.stale).lower(),
            "X-Vault-Schema-Version": SCHEMA_VERSION, "Cache-Control": "no-cache",
        }
        if not snap.stale and etag in request.headers.get("if-none-match", "").split(","):
            return Response(status_code=304, headers=headers)
        return JSONResponse(content=_response(request, hash=snap.version), headers=headers)

    @app.get("/api/health", response_model=HealthResponse)
    def health(request: Request) -> dict[str, Any]:
        snap = _snapshot(request)
        return _response(
            request, ok=not snap.stale, vault_exists=root.is_dir(), source_count=len(snap.sources),
            last_parse_ms=hub.last_parse_ms, issue_types=dict(Counter(i.issue for i in snap.issues)),
            uptime_seconds=round(time.monotonic()-hub.started, 3), stale=snap.stale,
        )

    @app.get("/api/summary", response_model=APIResponse)
    def summary(request: Request) -> dict[str, Any]:
        return _response(request, **_summary(_snapshot(request)))

    @app.get("/api/transactions", response_model=APIResponse)
    def transactions(
        request: Request, start_date: str | None = None, end_date: str | None = None,
    ) -> dict[str, Any]:
        snap = _snapshot(request)
        txs = _transactions(snap, start_date, end_date)
        return _response(
            request, transactions=[_transaction_dict(t) for t in txs], location_available=False,
            source_files=len(snap.sources), synced_at=snap.generated_at, latest_file_update=snap.data_as_of,
        )

    @app.get("/api/accounts", response_model=APIResponse)
    def accounts(request: Request) -> dict[str, Any]:
        return _response(request, accounts=[a.model_dump(mode="json") for a in _snapshot(request).csv.accounts])

    @app.get("/api/datasets", response_model=APIResponse)
    def datasets(request: Request) -> dict[str, Any]:
        return _response(request, datasets=list(_snapshot(request).datasets))

    @app.get("/api/dashboard", response_model=APIResponse)
    def dashboard(
        request: Request, start_date: str | None = None, end_date: str | None = None,
    ) -> dict[str, Any]:
        snap = _snapshot(request)
        txs = _transactions(snap, start_date, end_date)
        timeline = [{
            "date": t.date.isoformat(), "description": t.description, "amount": t.incoming or t.outgoing,
            "category": t.category, "kind": t.flow, "source": "transactions/master_ledger.csv",
        } for t in txs]
        return _response(
            request, **{k: v for k, v in snap.supplemental.items() if k != "budgets"},
            budgets=_budgets(snap), summary=_summary(snap),
            transactions=[_transaction_dict(t) for t in txs],
            accounts=[a.model_dump(mode="json") for a in snap.csv.accounts],
            datasets=list(snap.datasets), timeline={"entries": sorted(timeline, key=lambda t: t["date"])},
            location_available=False, source_files=len(snap.sources), synced_at=snap.generated_at,
            latest_file_update=snap.data_as_of,
        )

    @app.get("/api/planning", response_model=APIResponse)
    def planning(request: Request) -> dict[str, Any]:
        return _response(request, planned_expenses=_snapshot(request).supplemental["planned_expenses"])

    @app.get("/api/planned-expenses", response_model=APIResponse)
    def planned_expenses(request: Request) -> dict[str, Any]:
        return _response(request, planned_expenses=[
            {"creditor": r["creditor"], "amount": r["amount"], "due_date": r["due_date"]}
            for r in _snapshot(request).supplemental["liabilities"]
            if r["amount"] > 0 and r["creditor"] and r["creditor"][0].isalpha()
        ])

    @app.get("/api/viz/budget-allocation", response_model=APIResponse)
    def budget_allocation(request: Request) -> dict[str, Any]:
        budgets = _budgets(_snapshot(request))
        if not budgets:
            return _response(request, source=None, categories=[])
        budget = budgets[0]
        categories = sorted([
            {"category": c["category"] or c["position"], "amount": c["allocation"]}
            for c in budget["categories"] if c["position"].upper() != "SALARY" and c["allocation"] > 0
        ], key=lambda c: c["amount"], reverse=True)
        return _response(request, **{
            k: budget[k] for k in ("salary", "total_allocation", "remaining", "allocation_pct")
        }, source=budget["source_file"], categories=categories)

    @app.get("/api/viz/asset-composition", response_model=APIResponse)
    def asset_composition(request: Request) -> dict[str, Any]:
        accounts = _snapshot(request).csv.accounts
        buckets: list[dict[str, Any]] = [{
            "name": a.account_id, "amount": a.net_worth_contribution,
        } for a in accounts if a.include_net_worth]
        total = sum(a.net_worth_contribution for a in accounts)
        for bucket in buckets:
            bucket["pct"] = round(bucket["amount"]/total*100, 1) if total else 0
        return _response(
            request, buckets=buckets, total_assets=total,
            source="assets/master_accounts.csv",
        )

    @app.get("/api/viz/liability-schedule", response_model=APIResponse)
    def liability_schedule(request: Request) -> dict[str, Any]:
        return _response(request, liabilities=_snapshot(request).supplemental["liabilities"])

    @app.get("/api/viz/actual-vs-budget", response_model=APIResponse)
    def actual_vs_budget(request: Request) -> dict[str, Any]:
        actuals = [{
            **{k: row[k] for k in ("period", "budget", "actual", "variance", "variance_pct", "closing_date")},
            "source": row["source_file"],
        } for row in _snapshot(request).supplemental["actuals"]]
        return _response(request, actuals=sorted(actuals, key=lambda a: a["period"], reverse=True))

    @app.get("/api/viz/expense-by-category", response_model=APIResponse)
    def expense_by_category(
        request: Request, start_date: str | None = None, end_date: str | None = None,
    ) -> dict[str, Any]:
        txs = _transactions(_snapshot(request), start_date, end_date)
        grouped: dict[str, dict[str, int]] = defaultdict(lambda: {"amount": 0, "count": 0})
        for t in txs:
            if t.flow == "expense":
                grouped[t.category]["amount"] += t.outgoing
                grouped[t.category]["count"] += 1
        counts = Counter(t.flow for t in txs)
        return _response(
            request, categories=[{"category": k, **v} for k, v in sorted(
                grouped.items(), key=lambda item: item[1]["amount"], reverse=True,
            )], date_range={"start": start_date, "end": end_date}, currency="IDR",
            transaction_count=len(txs), income_count=counts["income"], transfer_count=counts["transfer"],
            excluded_counts={k: v for k, v in counts.items() if k != "expense"},
        )

    def cc_data(request: Request, days: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        snap = _snapshot(request)
        card_ids = {a.account_id for a in snap.csv.accounts if a.account_type == "kartu_kredit"}
        start = (datetime.now(UTC).date()-timedelta(days=days-1)).isoformat()
        today = datetime.now(UTC).date().isoformat()
        txs = [_transaction_dict(t) for t in _transactions(snap, start, today) if t.account_id in card_ids]
        remaining = sum(a.remaining_limit or 0 for a in snap.csv.accounts if a.account_id in card_ids)
        used = sum(a.debt or 0 for a in snap.csv.accounts if a.account_id in card_ids and a.include_net_worth)
        limit = used+remaining
        return {
            "credit_limit": limit, "available_credit": remaining, "pending_charges": used,
            "utilization_percent": round(used/limit*100, 2) if limit else None,
            "next_bill_amount": None, "days_to_bill": None, "last_updated": snap.data_as_of,
            "provisional": True,
        }, txs

    @app.get("/api/cc/utilization", response_model=APIResponse)
    def cc_utilization(request: Request) -> dict[str, Any]:
        data, _ = cc_data(request, 7)
        return _response(request, **data)

    @app.get("/api/cc/transactions", response_model=APIResponse)
    def cc_transactions(request: Request, days: int = Query(7, ge=1, le=366)) -> dict[str, Any]:
        _, txs = cc_data(request, days)
        return _response(request, transactions=txs, count=len(txs), days=days)

    @app.get("/api/cc/health", response_model=APIResponse)
    def cc_health(request: Request) -> dict[str, Any]:
        data, txs = cc_data(request, 3)
        return _response(request, status="provisional", utilization=data, recent_activity={"transactions_count": len(txs)})

    @app.get("/api/cc/alerts", response_model=APIResponse)
    def cc_alerts(request: Request) -> dict[str, Any]:
        data, _ = cc_data(request, 7)
        alerts = [{"type": "provisional_registry", "severity": "warning"}]
        if data["utilization_percent"] is not None and data["utilization_percent"] >= 80:
            alerts.append({"type": "high_utilization", "severity": "warning"})
        return _response(request, alerts=alerts, count=len(alerts))

    @app.get("/api/cc/breakdown", response_model=APIResponse)
    def cc_breakdown(request: Request, days: int = Query(30, ge=1, le=366)) -> dict[str, Any]:
        _, txs = cc_data(request, days)
        grouped: dict[str, int] = defaultdict(int)
        for t in txs:
            if t["flow"] == "expense":
                grouped[t["category"]] += t["outgoing"]
        return _response(request, categories=[{"category": k, "amount": v} for k, v in grouped.items()])

    @app.get("/api/cc/trend", response_model=APIResponse)
    def cc_trend(request: Request, days: int = Query(30, ge=1, le=366)) -> dict[str, Any]:
        _, txs = cc_data(request, days)
        grouped: dict[str, int] = defaultdict(int)
        for t in txs:
            if t["flow"] == "expense":
                grouped[t["date"]] += t["outgoing"]
        return _response(request, trend=[{"date": k, "amount": v} for k, v in sorted(grouped.items())])

    @app.get("/api/cc/summary", response_model=APIResponse)
    def cc_summary(request: Request) -> dict[str, Any]:
        data, txs = cc_data(request, 30)
        return _response(request, utilization=data, transaction_count=len(txs), status="provisional")

    return app


# No vault I/O until the first request. No frontend assets are generated or modified.
app = create_app()
