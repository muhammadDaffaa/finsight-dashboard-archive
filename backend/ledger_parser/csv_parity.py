"""Anonymized multiset parity diagnostics; never returns source row contents."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from pathlib import Path

from ledger_parser.csv_layer import CSVSnapshot, FrozenModel
from ledger_parser.models import ValidationIssue
from ledger_parser.parsers import parse_transactions


class DailyParity(FrozenModel):
    date: str
    csv_rows: int
    markdown_rows: int
    csv_only: int
    markdown_only: int
    markdown_unresolved: int


class ParityReport(FrozenModel):
    days: tuple[DailyParity, ...]
    invalid_markdown_dates: int
    markdown_issue_count: int
    markdown_reads_sibling_backups: bool = False
    markdown_reads_copies_in_transactions: bool = True


def _description(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def compare_markdown(vault_root: Path, snapshot: CSVSnapshot) -> ParityReport:
    issues: list[ValidationIssue] = []
    records = parse_transactions(vault_root, issues)
    csv_counts: Counter[tuple[str, str, int, int]] = Counter()
    md_counts: Counter[tuple[str, str, int, int]] = Counter()
    md_days: Counter[str] = Counter()
    unresolved: Counter[str] = Counter()
    invalid_dates = 0
    for tx in snapshot.transactions:
        csv_counts[(tx.date.isoformat(), _description(tx.description), tx.incoming, tx.outgoing)] += 1
    for record in records:
        try:
            day = date.fromisoformat(record.date).isoformat()
        except ValueError:
            invalid_dates += 1
            continue
        md_days[day] += 1
        kind = (record.raw_type or "").casefold()
        if kind not in {"income", "expense"} or record.amount < 0:
            unresolved[day] += 1
            continue
        md_counts[(
            day, _description(record.description),
            record.amount if kind == "income" else 0,
            record.amount if kind == "expense" else 0,
        )] += 1
    only_csv = csv_counts - md_counts
    only_md = md_counts - csv_counts
    csv_days = Counter(tx.date.isoformat() for tx in snapshot.transactions)
    csv_only_days: Counter[str] = Counter()
    md_only_days: Counter[str] = Counter()
    for key, count in only_csv.items():
        csv_only_days[key[0]] += count
    for key, count in only_md.items():
        md_only_days[key[0]] += count
    return ParityReport(
        days=tuple(DailyParity(
            date=day, csv_rows=csv_days[day], markdown_rows=md_days[day],
            csv_only=csv_only_days[day], markdown_only=md_only_days[day],
            markdown_unresolved=unresolved[day],
        ) for day in sorted(csv_days.keys() | md_days.keys())),
        invalid_markdown_dates=invalid_dates, markdown_issue_count=len(issues),
    )
