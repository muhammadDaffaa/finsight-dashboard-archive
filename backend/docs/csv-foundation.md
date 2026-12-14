# Read-only CSV foundation

The CSV data layer is now the canonical transaction/account source for all API
routes via [the schema-4 data hub](./data-hub.md); legacy markdown parsers remain
for diagnostics and other entities. The vault is only opened for reading. Local configuration is
private and ignored by Git; unknown values are handled conservatively.
Deployments must provide `config/accounts.yaml` and `config/category_map.yaml`.
Missing or invalid configuration is an explicit error, never a successful empty
snapshot.
The checked-in `config/accounts.example.yaml` and
`config/category_map.example.yaml` illustrate the schemas without source data.
Copy them to the ignored deployment filenames and replace anonymous placeholders
using authoritative evidence. The account example's A1/A2 identifiers must be
replaced with `account_key(label)` hashes; do not use the example as a real registry.

## Contract evidence and unresolved semantics

Read-only sources relative to the vault:

- `shared/contracts/ledger-contract-v2.md`, Category, Transaction Rules,
  Liability Rules, Corrections.
- `shared/ledger-boundaries.md`, Core Responsibilities and Ownership.
- `templates/validation-checklist.md`, Data Source and Angka & Perhitungan.
- `templates/transaction-template.md`, Kategori, Tipe, legacy mapping.
- `scripts/ledger_cli.py`, add/delete/update functions.

The contract separates category (budget POS) from event type. It did not define
a category-to-flow mapping, so the initial foundation marked categories
unclassified. **The owner's Prompts 3d and 4 supersede that initial policy**;
see [category-glossary.md](./category-glossary.md) and the tracked category
example for the authoritative flow mapping, cash-method handling and metric
exclusions. The historical contract observations below are retained as evidence,
not the current classification policy.

| Token | Evidence-backed meaning |
|---|---|
| cash | Not a contract category; unknown, not automatically a transfer |
| correction | Event type requiring corrected predecessor and supersedes; a CSV category alone cannot establish adjustment |
| Financial Allocation | Budget POS; not proof of saving, investment or expense |
| Future/Sinking Fund | Budget POS; no authoritative flow mapping |
| cicilan | Legacy template maps to Obligation **or** Debt Settlement; ambiguous |
| transfer | Event type for movement between own accounts, neither income nor expense; not an authorized category |
| SALARY | Authorized budget POS; event type remains independently required |
| em dash | Placeholder, not an authorized category |

`food`/`Food` is case normalization; `Baby_Needs`/`Baby Needs` is not an alias
declared by the reviewed documents; the final owner policy explicitly authorizes
the latter alias. Legacy template
aliases with a single target are configured explicitly. POS denotes a budget
position in the contract; the daily CSV's separate POS field is not defined by
these documents and is not treated as an account or flow.

The original CLI used `csv.writer`, not manual joining. The Phase B patch uses
`DictReader`/`DictWriter` with QUOTE_MINIMAL, named fields and UTF-8. Existing
unmodified row bytes are retained, including mixed line endings. Short/oversized
rows block writes: the CLI does not silently repair existing ledger corruption.
The standalone proposal and diff are kept here as reproducible project artifacts.
The tested patch was applied only after backing up the vault script externally;
the vault CLI itself was never run against original data.

## Accounts

Only `assets/master_accounts.csv` is canonical; `_fixed` is never read.
Configuration uses hashed normalized labels, with aliases taken only from the
CLI's explicit alias dictionary and only where the destination exists in master.
Phase B adds the two owner-approved aliases using hashed keys, targeting the
used-credit liability and the rental pocket respectively. Unknown stays
unassigned, not an alias. The ignored local YAML changes are recorded as
`accounts-aliases.patch` so the alias changes can be reviewed without changing the
Git ignore policy for local configuration.
Hashes avoid copying names, but are identifiers, not encryption.

The cash container is represented as `kantong` within the requested type set.
`remaining_limit` is a credit-card attribute with no balance or net-worth
contribution. `debt` exposes liability separately and contributes negatively when
enabled. An additional credit-card debt row is excluded pending reconciliation
with the used-credit row and produces a review issue; net worth is therefore
provisional. No opening balance is invented.

## Parsing and cache

Oversized canonical-order rows are reconstructed from the trailing five fields.
Only the description is rejoined; a repair issue records the data-row number.
Header aliases may be reordered for normal rows; oversized reordered rows fail
explicitly rather than guessing. Invalid dates, amounts and short rows fail with
a redacted error; no malformed row is silently discarded.

Synthetic IDs hash normalized ISO date/time, original description/account and
integer movements, then append duplicate occurrence order. IDs are stable for
unchanged input and independent of configuration/registry aliases.
Unknown accounts remain `unassigned`, with original source fields retained only
in memory and redacted from repr. Issues never embed source values.

The low-level CSVDataSource cache keys include both CSV and both config file
nanosecond mtimes and sizes. The API uses the broader VaultHub registry instead:
dynamic discovery, <=1 Hz stat, 300ms debounce and explicit stale last-good
fallback, described in [data-hub.md](./data-hub.md). Failures never masquerade as
fresh success; 503 applies when no valid snapshot has existed.

## Parity

Parity is a multiset comparison of date, whitespace/case-normalized description
and incoming/outgoing amounts. It omits accounts because markdown often has none.
Transfers, investment events, unknown types and invalid markdown dates are counted
as unresolved rather than assigned a guessed direction. Counts are diagnostic,
not financial reconciliation. Existing markdown parsing uses a nonrecursive
`transactions/*.md` glob, so sibling backup folders are excluded, but copied
markdown files directly inside `transactions/` are included.

The Prompt 3c read-only audit uses a different, direction-independent key:
calendar date, case-folded/whitespace-normalized description, absolute movement.
No CSV row currently has both incoming and outgoing nonzero. Results are multiset
counts, not fuzzy matches. Source-table dates are read directly rather than
assuming that every markdown filename is an ISO date.

The legacy parser yields 157 records: 154 with valid filename dates and three
with invalid filename dates. Twenty records have blank descriptions, zero parsed
amount and no type (nontransaction table rows leaking into the parser). Extracting
only dated descriptive source-table rows and using their date cells yields 137
records, including the three records whose source dates are valid despite their
noncanonical filename. Against 153 CSV rows this gives 100 matches, 53 CSV-only
and 37 markdown-only. The unfiltered parser-key comparison instead gives 100
matches, 53 CSV-only, 54 valid-date markdown-only and three undatable records.
These are different populations and must not be mixed.

Among source-table residuals, eight pairs share date and description but differ
in amount. Three additional pairs share date and amount but have different
descriptions: these are candidates, not proven identities. The remaining 42
CSV rows and 26 source-table markdown rows have no candidate under these checks;
absence of a matching key does not establish that the real event is unrecorded.
None of the seven explicitly typed markdown transfers has a same-date/same-amount
CSV counterpart, so a two-CSV-sides/one-markdown-side explanation is unproven.
Do not delete backup records on the strength of this incomplete reconciliation.

Recommended provisional canonical coverage is CSV for the observed October 15
through November 4 interval, with markdown retained as supplemental evidence.
November 2 through 4 has 14 CSV rows and no parsed markdown rows; overlapping
October/November 1 records still need owner reconciliation. This recommendation
does not switch the existing API or declare conflicting CSV entries correct.

## Validation

Run from backend with the project's existing interpreter:
`PYTHONPATH=..:. PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python -B -m pytest tests -p no:cacheprovider --basetemp="$(mktemp -d /tmp/finsight-pytest-XXXXXX)"`.
Real-vault tests are opt-in via `FINSIGHT_TEST_VAULT`; they assert structural
counts only and do not print source rows. Test temporary files must live in
`/tmp`, never in the vault or project. Use a fresh directory per run to avoid
pytest clearing a reused baseline directory.
CLI proposal tests instead use explicitly scoped temporary directories in `/tmp`.
They verify byte-preserving round trips, quoted/multiline descriptions, alias
normalization, unknown-account rejection before writes, explicit Unknown support,
and refusal to mutate malformed CSVs. The real CSV was copied to `/tmp` and its
151 normal ledger records and 10 master records round-tripped byte-identically.

## Phase B cleanup and approved ledger repair

Per-candidate reference checks included vault scripts, frontend/backend sources,
systemd, cron and Obsidian configuration/wiki links. The fixed master and two
script cache directories (9 files total) were moved to external quarantine.
Nonempty extensionless files were retained: accidental redirect origin was not
established. B2 remains deferred because the October/November discrepancy is not
fully explained; B3 remains list-only. An external mtime/size manifest captures
all vault files before these operations.

After the owner's explicit SETUJU, the original ledger was backed up externally
to `~/finsight-trash/2026-11-05/vault/transactions/master_ledger.csv`.
Only the descriptions in data records 124 and 132 were quoted, without a
file-wide CSV rewrite. All 153 data records now have seven fields, the header
and other 151 records are byte-identical, and synthetic IDs are unchanged.
Whole-vault mtime/size manifests before and after the approved repair are stored
in the quarantine root; only the ledger changed. The original real-vault test
and this document were backed up under the quarantine's
`project-before-approved-ledger-repair/` before edits.
The live structural test now requires zero repair issues; synthetic tests retain
coverage for oversized-row reconstruction in memory. No CLI or service was run
to perform the repair.

Prompt 3c quarantined six existing project `.test_tmp_*` directories externally,
preserving file bytes and mtimes. The ignore rule remains as a safety net, not
permission to create new project test caches. All 17 extensionless vault files
were retained: they contain pipe-delimited date/data text, not demonstrated
disposable status output. No vault files changed during that audit.

The baseline live-vault test `test_real_vault_type_totals_unchanged` already
failed before the CSV changes: mutable live data no longer matched its historical
totals. It now checks repeatable type counts and issue counts without asserting
private financial values. A deterministic synthetic test anchors income,
expense and transfer totals instead. No markdown parser behavior was changed.
