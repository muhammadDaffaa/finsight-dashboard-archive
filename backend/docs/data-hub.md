# CSV API data hub (schema 4)

All 21 data routes in `main.py`, including CC routes, use the same `VaultHub`
instance. Legacy markdown transaction/dashboard/summary/timeline parsers and
`cc_monitoring/api.py` are not mounted by this application. Markdown parsers
remain available for offline diagnostics and nontransaction entities.

Required sources: `transactions/master_ledger.csv`, `assets/master_accounts.csv`,
and the two ignored local configuration YAMLs. Discovery includes
`budgets/actuals/*.csv`, `daily/**/*.csv`, budget-period/closing markdown,
the master-budget markdown, savings, liabilities, receivables, recursive
investment markdown and planned-expenses JSON. Each refresh rediscovers sources.
Unknown CSV headers receive `unknown_csv_schema` and remain a separate dataset.
Known schemas with corrupt fields fail refresh instead of dropping records.
Daily rows are never merged into transactions; `ledger_overlap_rows` uses
date, normalized description and absolute movement, preserving multiplicity.

`meta` accompanies every data/error JSON response: schema version, UTC generation
and data-as-of timestamps, source-relative path/mtime/row counts, issue count and
stale status. Data-as-of excludes configuration timestamps. CSV rows count data
records; markdown rows count table rows (including headers); JSON counts records.
Issues expose no source row or description. OpenAPI is at `/api/openapi.json`;
interactive documentation at `/api/docs`.

Stat/discovery is throttled to once per second per process under a lock. Atomic
inode replacement is temporarily stale, then reparsed; missing sources from the
last good registry remain stale until restored (restart only after intentionally
removing a source). Unsafe saves and parser errors retain last-good data, never
partially update entities. A recent save or absent final newline is reread after
300ms; a stable complete CSV without a trailing newline is valid. Signature
checks bracket the parse. Transient errors disappear after the next valid parse.
Initial invalid/unavailable sources return 503; cached valid data returns 200
with stale metadata. Sources are content-hashed for `/api/version`; unchanged
valid versions support ETag/304. HTTP 304 has no body by definition and instead
carries ETag, X-Vault-Stale and X-Vault-Schema-Version.

## Intentional API compatibility changes

Transactions and the dashboard now project only ledger CSV, retaining legacy
`amount`, `raw_type`, date filters and synchronization keys while adding CSV
fields. CSV has no location: `location=null`, `location_available=false`.
Expense charts include only `expense`, excluding allocation, adjustment,
debt-payment and transfer flows. Adjustments must not enter cash flow or savings
rate; no savings-rate formula is invented.

Former bare arrays now have named collections plus metadata:
`planned_expenses`, `liabilities`, `actuals`, CC `categories` and CC `trend`.
Assets/net worth use the canonical account registry; unused card limit never
becomes an asset. Supplemental legacy markdown assets remain a separate
dashboard dataset, not added to registry balances (avoids double counting).
CC derives provisional limits/debt from registry roles and never uses old
hardcoded values/due dates or guesses a bill. Unavailable bill fields are null
and provisional status is explicit. Frontend integration is not modified:
existing frontend finance loading is server-side vault I/O, and CC browser
widgets call same-origin URLs without a configured backend proxy.

`docs/review/missing-rows.csv` is ignored, owner-only mode 0600. It has 24
historical rows supported by backup union and 18 unmatched extensionless-file
rows (42 total). Historical rows identify all supporting backup paths. Unknown
extensionless category/type fields are blank, not inferred.

The new user service uses journald and logs only source counts, issue counts
and parse duration. Access logs and arbitrary exception/input dumps are disabled;
health metadata and process exit status provide operational failure signals.
