"""CSV adapter tests: synthetic values only; real-vault checks expose counts."""

from __future__ import annotations

import csv
import os
from collections import Counter
from datetime import date, time
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from ledger_parser.csv_layer import (
    AccountsConfig,
    CSVDataSource,
    CSVSourceError,
    account_key,
    parse_accounts,
)
from ledger_parser.csv_parity import compare_markdown
from ledger_parser.parsers import parse_transactions


def write_csv(path: Path, rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)


@pytest.fixture
def source(tmp_path: Path) -> CSVDataSource:
    config = tmp_path / "config"
    config.mkdir()
    key = account_key("synthetic-account")
    (config / "accounts.yaml").write_text(yaml.safe_dump({
        "schema_version": 1,
        "accounts": {key: {"type": "bank", "include_net_worth": True, "role": "balance"}},
        "aliases": {account_key("synthetic-alias"): key},
    }))
    (config / "category_map.yaml").write_text(yaml.safe_dump({
        "schema_version": 1, "categories": {"Food": "expense"}, "aliases": {"food": "Food"},
    }))
    write_csv(tmp_path / "assets/master_accounts.csv", [
        ["Akun", "Saldo", "Terakhir_Update", "Keterangan"],
        ["synthetic-account", "80", "2026-01-02", "synthetic"],
    ])
    write_csv(tmp_path / "transactions/master_ledger.csv", [
        ["Tanggal", "Keterangan", "Kategori", "Subkategori", "Akun", "Masuk", "Keluar"],
        ["2026-01-02 12:34", "synthetic", "food", "-", "synthetic-alias", "0", "7"],
    ])
    return CSVDataSource(tmp_path, config)


def test_datetime_alias_and_stable_unique_ids(source: CSVDataSource) -> None:
    with source.ledger_path.open("a", newline="") as stream:
        csv.writer(stream).writerow([
            "2026-01-02 12:34", "synthetic", "food", "-", "synthetic-alias", "0", "7",
        ])
    one = source.read()
    two = CSVDataSource(source.ledger_path.parents[1], source.accounts_path.parent).read()
    assert len({t.transaction_id for t in one.transactions}) == 2
    assert [t.transaction_id for t in one.transactions] == [t.transaction_id for t in two.transactions]
    tx = one.transactions[0]
    assert tx.date == date(2026, 1, 2)
    assert tx.time == time(12, 34)
    assert tx.account_id == one.accounts[0].account_id
    assert tx.flow == "expense"


def test_extra_columns_rejoined_and_unknown_preserved(source: CSVDataSource) -> None:
    with source.ledger_path.open("a") as stream:
        stream.write("2026-01-03,part one,part two,part three,NewToken,-,unknown,0,9\n")
    result = source.read()
    tx = result.transactions[-1]
    assert tx.description == "part one,part two,part three"
    assert tx.incoming == 0 and tx.outgoing == 9
    assert tx.account_id == "unassigned" and tx.flow == "unclassified"
    assert tx.date == date(2026, 1, 3) and tx.time is None
    assert {(i.line, i.issue) for i in result.issues} == {
        (2, "extra_columns_repaired"), (2, "unknown_account_unassigned"),
        (2, "unclassified_category"),
    }
    assert all(i.raw is None for i in result.issues)
    assert "part one" not in repr(result)


def test_quoted_commas_are_not_repaired(source: CSVDataSource) -> None:
    with source.ledger_path.open("a", newline="") as stream:
        csv.writer(stream).writerow(["2026-01-03", "one,two", "Food", "-", "synthetic-account", "0", "9"])
    result = source.read()
    assert result.transactions[-1].description == "one,two"
    assert not result.issues


@pytest.mark.parametrize("target", ["ledger_path", "master_path", "accounts_path", "categories_path"])
def test_cache_no_read_then_mtime_invalidates(source: CSVDataSource, target: str) -> None:
    first = source.read()
    with patch("ledger_parser.csv_layer._rows", side_effect=AssertionError("cache reread")):
        assert source.read() is first
    path = getattr(source, target)
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    with patch("ledger_parser.csv_layer._rows", wraps=__import__(
        "ledger_parser.csv_layer", fromlist=["_rows"],
    )._rows) as reader:
        assert source.read() is not first
        assert reader.call_count == 2


def test_missing_source_never_returns_stale_cache(source: CSVDataSource) -> None:
    source.read()
    source.master_path.rename(source.master_path.with_suffix(".missing"))
    with pytest.raises(CSVSourceError, match="unavailable"):
        source.read()


def test_limit_not_balance_and_debt_negative(source: CSVDataSource) -> None:
    config = AccountsConfig.model_validate({
        "schema_version": 1,
        "accounts": {account_key("synthetic-account"): {
            "type": "kartu_kredit", "include_net_worth": True, "role": "remaining_limit",
        }},
    })
    issues = []
    account = parse_accounts(source.master_path, config, issues)[0]
    assert account.balance is None and account.debt is None
    assert account.remaining_limit == 80
    assert account.net_worth_contribution == 0 and not account.include_net_worth
    assert len(issues) == 1
    rule = config.accounts[account.account_id].model_copy(update={"role": "debt"})
    debt_config = AccountsConfig(schema_version=1, accounts={account.account_id: rule})
    debt = parse_accounts(source.master_path, debt_config, [])[0]
    assert debt.debt == 80 and debt.balance is None
    assert debt.net_worth_contribution == -80
    unknown = parse_accounts(source.master_path, AccountsConfig(schema_version=1, accounts={}), issues)[0]
    assert unknown.account_type is None and not unknown.include_net_worth
    assert issues[-1].issue == "unclassified_account"


@pytest.mark.parametrize("row,reason", [
    (["bad-date", "SECRET", "Food", "-", "synthetic-account", "0", "9"], "invalid date"),
    (["2026-01-02", "SECRET", "Food", "-", "synthetic-account", "0", "bad"], "invalid integer"),
    (["2026-01-02", "SECRET"], "invalid field count"),
])
def test_bad_row_explicit_redacted_error(source: CSVDataSource, row: list[str], reason: str) -> None:
    with source.ledger_path.open("a", newline="") as stream:
        csv.writer(stream).writerow(row)
    with pytest.raises(CSVSourceError, match=reason) as error:
        source.read()
    assert "SECRET" not in str(error.value)


def test_header_aliases_reordering_and_oversize_rejection(source: CSVDataSource) -> None:
    write_csv(source.ledger_path, [
        ["outgoing", "incoming", "account_id", "subcategory", "category", "description", "datetime"],
        ["3", "0", "synthetic-account", "-", "Food", "synthetic", "2026-01-02"],
    ])
    assert source.read().transactions[0].outgoing == 3
    with source.ledger_path.open("a") as stream:
        stream.write("3,0,synthetic-account,-,Food,one,two,2026-01-02\n")
    with pytest.raises(CSVSourceError, match="invalid field count"):
        source.read()


def test_bad_header_and_bad_config_explicit(source: CSVDataSource) -> None:
    source.categories_path.write_text("schema_version: 1\ncategories: {Food: invented_flow}\n")
    with pytest.raises(CSVSourceError, match="configuration"):
        source.read()
    source.categories_path.write_text("schema_version: 1\ncategories: {}\n")
    source.ledger_path.write_text("Tanggal,Tanggal\n")
    with pytest.raises(CSVSourceError, match="header"):
        source.read()


def test_cache_detects_change_during_parse(source: CSVDataSource) -> None:
    real_stat = source._stat
    calls = 0

    def changing_stat() -> tuple[tuple[int, int], ...]:
        nonlocal calls
        calls += 1
        signature = real_stat()
        return signature if calls == 1 else ((0, 0),)

    with (
        patch.object(source, "_stat", side_effect=changing_stat),
        pytest.raises(CSVSourceError, match="changed during parse"),
    ):
        source.read()
    assert source.read().transactions


def test_parity_excludes_sibling_backup_but_includes_direct_copy(source: CSVDataSource) -> None:
    root = source.ledger_path.parents[1]
    table = (
        "| Deskripsi | Jumlah | Tipe |\n|---|---|---|\n"
        "| synthetic | 7 | expense |\n"
    )
    (root / "transactions/2026-01-02.md").write_text(table)
    (root / "transactions/2026-01-02-copy.md").write_text(table)
    backup = root / "transactions-backup"
    backup.mkdir()
    (backup / "2026-01-02.md").write_text(table)
    report = compare_markdown(root, source.read())
    assert report.invalid_markdown_dates == 1
    assert report.days[0].csv_only == 0
    assert report.days[0].markdown_only == 0
    assert report.days[0].markdown_rows == 1


def test_parity_multiset_and_unresolved(source: CSVDataSource) -> None:
    root = source.ledger_path.parents[1]
    (root / "transactions/2026-01-02.md").write_text(
        "| Deskripsi | Jumlah | Tipe |\n|---|---|---|\n"
        "| synthetic | 7 | expense |\n| synthetic | 7 | expense |\n"
        "| transfer synthetic | 3 | transfer |\n"
    )
    report = compare_markdown(root, source.read())
    assert report.days[0].markdown_only == 1
    assert report.days[0].markdown_unresolved == 1


def test_synthetic_markdown_type_totals(tmp_path: Path) -> None:
    directory = tmp_path / "transactions"
    directory.mkdir()
    (directory / "2026-01-02.md").write_text(
        "| Deskripsi | Jumlah | Tipe |\n|---|---|---|\n"
        "| synthetic income | 100 | income |\n"
        "| synthetic expense | 7 | expense |\n"
        "| synthetic transfer | 13 | transfer |\n"
    )
    issues = []
    records = parse_transactions(tmp_path, issues)
    assert len(records) == 3 and not issues
    totals = {
        kind: sum(t.amount for t in records if t.raw_type == kind)
        for kind in ("income", "expense", "transfer")
    }
    assert totals == {"income": 100, "expense": 7, "transfer": 13}


@pytest.mark.skipif(not os.environ.get("FINSIGHT_TEST_VAULT"), reason="opt-in read-only vault test")
def test_real_vault_structure_only() -> None:
    root = Path(os.environ["FINSIGHT_TEST_VAULT"])
    before = {str(p.relative_to(root)): (p.stat().st_mtime_ns, p.stat().st_size)
              for p in root.rglob("*") if p.is_file()}
    source = CSVDataSource(root)
    first = source.read()
    second = CSVDataSource(root).read()
    counts = Counter(i.issue for i in first.issues)
    assert len(first.accounts) == 10
    assert len(first.transactions) == 153
    assert counts["extra_columns_repaired"] == 0
    with source.ledger_path.open(encoding="utf-8-sig", newline="") as stream:
        raw_rows = list(csv.reader(stream))[1:]
    assert len(raw_rows) == 153
    assert all(len(row) == 7 for row in raw_rows)
    for number in (124, 132):
        raw = raw_rows[number - 1]
        parsed = first.transactions[number - 1]
        parsed_correctly = (
            parsed.description == raw[1]
            and parsed.source_account == raw[-3]
            and parsed.incoming == int(raw[-2])
            and parsed.outgoing == int(raw[-1])
        )
        assert parsed_correctly
    assert counts["unknown_account_unassigned"] == 16
    unknown_rows = [t for t in first.transactions if t.source_account.casefold() == "unknown"]
    assert len(unknown_rows) == 16
    assert all(t.account_id == "unassigned" for t in unknown_rows)
    assert counts["unclassified_category"] == 7
    assert counts["payment_method_without_category"] == 1
    assert counts["ambiguous_payment_direction"] == 7
    assert counts["zero_amount"] == 10
    assert Counter(t.flow for t in first.transactions) == {
        "expense": 129, "unclassified": 7, "allocation": 4, "debt_payment": 8,
        "income": 3, "transfer": 1, "adjustment": 1,
    }
    assert len({t.transaction_id for t in first.transactions}) == 153
    assert [t.transaction_id for t in first.transactions] == [t.transaction_id for t in second.transactions]
    assert all(a.account_type is not None for a in first.accounts)
    assert all(a.balance is None and a.net_worth_contribution == 0
               for a in first.accounts if a.remaining_limit is not None)
    report = compare_markdown(root, first)
    assert sum(d.csv_rows for d in report.days) == 153
    after = {str(p.relative_to(root)): (p.stat().st_mtime_ns, p.stat().st_size)
             for p in root.rglob("*") if p.is_file()}
    assert before == after


@pytest.mark.parametrize("incoming,outgoing,expected_flow", [
    ("5", "0", "income"),
    ("0", "5", "expense"),
    ("0", "0", "unclassified"),
    ("5", "5", "unclassified"),
    ("-5", "0", "unclassified"),
    ("0", "-5", "unclassified"),
])
def test_owner_cash_method_direction_and_issue(
    source: CSVDataSource, incoming: str, outgoing: str, expected_flow: str,
) -> None:
    config = source.categories_path
    config.write_text(yaml.safe_dump({
        "schema_version": 1, "categories": {},
        "payment_methods": {"cash": "cash"},
    }))
    with source.ledger_path.open("a", newline="") as stream:
        csv.writer(stream).writerow([
            "2026-01-03", "synthetic", "cash", "-", "synthetic-account", incoming, outgoing,
        ])
    result = source.read()
    tx = result.transactions[-1]
    assert tx.category == "Tanpa kategori"
    assert tx.payment_method == "cash" and tx.flow == expected_flow
    issues = [i.issue for i in result.issues if i.line == 2]
    assert "payment_method_without_category" in issues
    assert ("ambiguous_payment_direction" in issues) == (expected_flow == "unclassified")
    assert ("unclassified_category" in issues) == (expected_flow == "unclassified")


def test_owner_example_policy_metrics_and_stable_ids(source: CSVDataSource) -> None:
    example = Path(__file__).resolve().parents[1] / "config/category_map.example.yaml"
    source.categories_path.write_bytes(example.read_bytes())
    with source.ledger_path.open("a", newline="") as stream:
        writer = csv.writer(stream)
        for token in (
            "correction", "Financial Allocation", "Future/Sinking Fund", "transfer",
            "cicilan", "Obligation", "Debt Settlement", "\u2014", "Baby_Needs", "NEW",
        ):
            writer.writerow([
                "2026-01-03", "synthetic", token, "-", "synthetic-account", "0", "5",
            ])
    original = source.read()
    assert original.transactions[0].flow == "expense"
    by_token = {t.category: t for t in original.transactions}
    adjustment = by_token["correction"]
    assert adjustment.flow == "adjustment"
    assert adjustment.exclude_from_cash_flow and adjustment.exclude_from_savings_rate
    assert by_token["Financial Allocation"].flow == "allocation"
    assert by_token["Future/Sinking Fund"].flow == "allocation"
    assert by_token["transfer"].flow == "transfer"
    assert by_token["transfer"].exclude_from_cash_flow
    assert by_token["cicilan"].flow == "debt_payment"
    assert by_token["Obligation"].flow == "expense"
    assert by_token["Tanpa kategori"].flow == "expense"
    assert by_token["Baby Needs"].flow == "expense"
    unresolved = {"NEW"}
    assert all(by_token[t].flow == "unclassified" for t in unresolved)
    assert sum(i.issue == "unclassified_category" for i in original.issues) == len(unresolved)
    assert all(not t.exclude_from_savings_rate for t in original.transactions if t.flow != "adjustment")
    source.categories_path.write_text("schema_version: 1\ncategories: {}\n")
    revised = source.read()
    assert [t.transaction_id for t in original.transactions] == [
        t.transaction_id for t in revised.transactions
    ]
