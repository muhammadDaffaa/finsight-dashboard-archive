# Category glossary: definisi pemilik

Authority: the owner's Prompt 3d and final Prompt 4, not the AI-authored vault contract. These
definitions supersede the earlier conservative mapping. Vault documents remain
unchanged. Category tokens are public schema; no account or transaction values
are copied into this glossary.

| Category token | Flow | Meaning / policy |
|---|---|---|
| SALARY | income | Owner-defined income |
| Food, Groceries, Transport, Lifestyle, Health, Baby Needs, Charity, Core Living | expense | Owner-defined expense categories |
| transfer | transfer | Neutral movement, excluded from cash flow |
| correction | adjustment | Historical ledger correction before the master CSV; excluded from cash flow and savings rate |
| Financial Allocation, Future/Sinking Fund | allocation | Saving for scheduled expenditure; not automatically consumption or permanent saving |
| cash | direction-derived | Physical cash payment method, not a category; category becomes `Tanpa kategori`, with an issue |
| cicilan | debt_payment | Debt repayment, separate from consumption |
| Obligation | expense | Owner-defined expense |
| Debt Settlement | expense | Alias of Obligation |
| Baby_Needs | expense | Alias of Baby Needs |
| em dash | direction-derived | `Tanpa kategori`, derive income/expense from direction, with issue |

`allocation` is deliberately distinct from `saving` and `expense`. This foundation
does not calculate a savings rate or infer its formula. Consumers must honor
`exclude_from_cash_flow` and `exclude_from_savings_rate`; in particular an
adjustment must not enter either metric. Transfers are neutral, not income or
expense. These are explicit read-only eligibility properties, not new totals.

For cash, a positive incoming-only row gives income and a positive outgoing-only
row gives expense. Both columns populated, both zero, or negative directions
remain unclassified with `ambiguous_payment_direction`. Every cash-method row
has `payment_method_without_category`, even when direction is clear.

The existing single-target legacy aliases remain. `food` normalizes to `Food`;
`Baby_Needs` now aliases `Baby Needs`. Unknown new
tokens also remain unclassified. Synthetic IDs are independent of these mappings.

Prompt 3d: expense 126, unclassified 18, allocation 4, income 3, transfer 1,
adjustment 1. Final Prompt 4: expense 129, debt_payment 8, unclassified 7,
allocation 4, income 3, transfer 1, adjustment 1. The seven unclassified records
have no direction: six em dash and one cash-method record. Debt Settlement has
no source rows in the current CSV. All ten zero/zero records are retained and
receive `zero_amount`; an explicitly classified zero-valued allocation is not
reclassified. Unknown future tokens still produce `unclassified_category`.

The local `config/category_map.yaml` is ignored. The tracked
`config/category_map.example.yaml` contains the complete owner-defined category
policy and legacy aliases, without any transaction or account data.

## Read-only source profiles

The cash-method record has no nonzero direction, so the owner rule cannot assign
income or expense to it; it remains unclassified under `Tanpa kategori`.
The historical correction has one outgoing record. The two Financial Allocation
records have zero directions. Future/Sinking Fund has one incoming and one
outgoing record. No positive equal-movement opposite-account pair was established
for any of these four tokens. Zero-valued lookalikes are not evidence of transfers.

## Prompt 3d backup audit

Parity uses the Prompt 3c source-table residuals: 53 CSV-only and 37 markdown-only
records. The key is ISO calendar date, case-folded/whitespace-normalized
description, and absolute movement, with duplicate multiplicity retained.
Oversized backup rows are reconstructed in memory only. Unparseable dates are
excluded explicitly, so the following are counts over readable backup records,
not claims that unreadable records cannot contain a counterpart.

| Backup suffix | Readable records | Excluded records | CSV-only keys found | MD-only keys found |
|---|---:|---:|---:|---:|
| .backup | 147 | 0 | 39 | 21 |
| .backup_final | 149 | 1 | 44 | 4 |
| .backup_sync | 148 | 0 | 40 | 20 |
| .before_rebuild | 162 | 16 | 40 | 11 |

Across the backup union, 44 CSV residual keys and 24 markdown residual keys
occur. The 24 historical markdown keys are absent from the current CSV. None
has a same-date/same-description different-amount counterpart in the current
CSV, but description edits, retiming or removal cannot be distinguished without
an authoritative rebuild log. Presence/absence is established, causality is not.

For the 19 markdown-only records on October 23, readable backup support is
16, 0, 15 and 3 records respectively in the order above. For the 12 CSV-only
October 24 records, all four backups already contain all 12: they are not newly
introduced solely by the final CSV rebuild.

The October 23 source markdown types are: income 2, expense 14, transfer 3.
By category/type: SALARY/income 2, Groceries/expense 4, Financial
Allocation/expense 1, Debt Settlement/expense 2, Lifestyle/expense 3,
Core Living/expense 1, Obligation/expense 1, Charity/expense 1,
Transport/expense 1, em dash/transfer 3.
These are source types, not reclassified owner flows. The October 24 CSV
residuals were cicilan/unclassified 8, em dash/unclassified 3 and
transfer/transfer 1 under the Prompt 3d mapping; final policy reclassifies cicilan.

The single explicitly categorized CSV transfer is incoming-only, with no
opposite-direction other-account same-date/equal-movement pair. None of the
seven typed markdown transfer keys occurs in the readable records of any of the
four backups. Transfers under other categories cannot be inferred from this.

## Extensionless-file audit

Stable labels F01 through F17 refer to the sorted extensionless-file inventory
used by Prompt 3c. Date/description/absolute-movement keys are extracted from
three pipe-separated cells; all numeric cells passed strict integer validation.
F01 has 18 matching and two nonmatching records. Each of F02 through F17 has
zero matching and one nonmatching record. No file meets the 100-percent-match
criterion, so no vault file is quarantined in Prompt 3d. No vault script is run.
