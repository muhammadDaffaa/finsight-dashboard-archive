# Finsight Dashboard — Archive

> **Status: RETIRED 14 Dec 2026.** This is a clean source snapshot of the
> personal-finance dashboard that ran on Alex's Raspberry Pi
> (`~/Projects/FinsightDashboard`) until it was superseded by
> **Pocket Ledger** (standalone). The services were stopped and the
> project deleted from the Pi on 14 Dec 2026; this repo is the archive.

## What it was

A read-only personal finance dashboard over CSV/Obsidian-vault data:

- **Backend** — FastAPI (Python) served by Uvicorn on port **8000**.
  Read-only CSV data hub: summary, transactions, accounts, datasets,
  dashboard, planning/planned-expenses, budget/asset/liability charts,
  and credit-card monitoring endpoints (`/api/cc/*`).
- **Frontend** — Astro + React (MUI, Tailwind, Recharts/Chart.js) SSR
  app on port **4321**: dashboard home (`index.astro`), transactions
  page (`transaksi.astro`), and a credit-card monitoring page
  (`cc-monitoring.astro`).
- **Data source** — CSV exports + the Obsidian vault on the Pi. The
  backend parsed and cached them; it never wrote back.

It had no dependency on Pocket Ledger, the trading-alerts bot, or the
Azure Assessment project (verified before retirement).

## What's in this repo (70 files)

| Path | Contents |
|---|---|
| `backend/main.py` | FastAPI app, all `/api/*` endpoints |
| `backend/ledger_parser/` | CSV layer, parsers, models, vault hub, parity checks |
| `backend/cc_monitoring/` | Credit-card monitoring API, models, parser |
| `backend/config/` | `logging.json` + example YAML configs (real config excluded) |
| `backend/docs/` | Runbook, CSV foundation, data-hub schema, category glossary, proposals/patches |
| `backend/tests/` | 10 pytest files (API, parsers, CSV layer, vault hub, planned expenses, …) |
| `backend/requirements.txt`, `pyproject.toml` | Pinned Python deps (FastAPI, Uvicorn, Pydantic, PyYAML, pytest, …) |
| `frontend/src/` | Astro pages/layouts, React CC-monitoring components, `lib/finance.ts`, styles |
| `frontend/package.json` + lockfile | Astro 7, React 19, MUI 7, Tailwind 4 (Node >= 22) |
| `frontend/*.sh`, `CC-MONITORING-INTEGRATION.md` | Env-switch/deploy helper scripts and integration notes |
| `deploy/systemd/` | The 3 user units exactly as last deployed (backend, dashboard, transaction-check) |
| `scripts/generate_asset_summary.py` | Asset-vs-liability summary generator from the Obsidian vault |
| Root `*.html` / `test-dashboard.js` / `run_dashboard.py` / `cc_monitoring_standalone.py` | Standalone debug/test pages and launchers from development |

## What is NOT here (excluded on purpose)

- `.env`, `.env.dev`, `.env.prod` — secrets. The original frontend git
  history tracked these files, which is why this archive is a clean
  snapshot instead of a history push.
- `backend/config/accounts.yaml`, `category_map.yaml` — personal config
  (only the `.example.yaml` templates are included).
- All data: CSV files, databases, Obsidian vault content, logs.
  The data still lives on the Pi (`~/Documents/Obsidian/Finsight*`,
  `~/Backups/sqlite/`) and was intentionally not deleted.
- Build/runtime artifacts: `.venv`, `node_modules`, `dist`, caches.

## Provenance

- Snapshot taken 13 Dec 2026 from the Pi working tree.
- Original HEADs: parent repo `66d9938` (5 Nov 2026, last code change),
  frontend repo `4dfa948` (branch `ui-enhance`).
- Retired 14 Dec 2026: services stopped/disabled, project + Node
  runtime deleted, ports 8000/4321 verified closed, Pocket Ledger
  health verified unaffected.

## If you ever want to run it again

You would need to recreate what was excluded: frontend `.env`
(backend URL/port), `backend/config/accounts.yaml` +
`category_map.yaml` from the examples, and the CSV/vault data.
Then: `pip install -r backend/requirements.txt`, run
`uvicorn main:app --port 8000` from `backend/`; `npm install &&
npm run build && npm start` in `frontend/` (port 4321). The units in
`deploy/systemd/` show the exact production commands used on the Pi.
