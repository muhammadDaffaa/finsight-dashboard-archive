"""Never import or execute the vault CLI: use project proposal and /tmp copies."""

from __future__ import annotations

import csv
import importlib.util
import io
import tempfile
from pathlib import Path
from types import ModuleType

import pytest

PROPOSAL = Path(__file__).resolve().parents[1] / "docs" / "ledger_cli_proposed.py"


@pytest.fixture
def cli() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cli_proposal", PROPOSAL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="finsight-cli-", dir="/tmp") as directory:
        root = Path(directory)
        module.ACC_PATH = str(root / "accounts.csv")
        module.LEDGER_PATH = str(root / "ledger.csv")
        Path(module.ACC_PATH).write_bytes(
            b"Akun,Saldo,Terakhir_Update,Keterangan\n"
            b"Synthetic,100,2026-01-01,note\n"
            b"CC_BCA_Terpakai,40,2026-01-01,note\n"
            b"Jago_Sewa,60,2026-01-01,note\n"
        )
        Path(module.LEDGER_PATH).write_bytes(
            b"Tanggal,Keterangan,Kategori,Subkategori,Akun,Masuk,Keluar\n"
            b"2026-01-01,synthetic,Food,-,Synthetic,0,7\n"
            b'2026-01-02,"synthetic, comma",Food,-,Synthetic,0,9\r\n'
        )
        yield module


def test_shorter_than_original_and_named_columns() -> None:
    assert len(PROPOSAL.read_text().splitlines()) < 173
    source = PROPOSAL.read_text()
    assert "DictReader" in source and "DictWriter" in source and "QUOTE_MINIMAL" in source
    assert "row[4]" not in source and "row[6]" not in source


def test_roundtrip_normal_rows_byte_identical(cli: ModuleType) -> None:
    for path in (cli.ACC_PATH, cli.LEDGER_PATH):
        before = Path(path).read_bytes()
        table = cli.read_table(path)
        cli.save_table(path, table, [dict(row) for row, _ in table[2]])
        assert Path(path).read_bytes() == before


def test_add_preserves_normal_ledger_bytes_and_quotes(cli: ModuleType) -> None:
    before = Path(cli.LEDGER_PATH).read_bytes()
    cli.add_transaction("2026-01-03", 'synthetic, "quoted"\nmultiline', "3", "synthetic", "Food")
    after = Path(cli.LEDGER_PATH).read_bytes()
    assert after.startswith(before)
    rows = list(csv.DictReader(io.StringIO(after.decode(), newline="")))
    assert len(rows) == 3 and all(None not in row for row in rows)
    assert rows[-1]["Keterangan"] == 'synthetic, "quoted"\nmultiline'
    assert rows[-1]["Akun"] == "Synthetic"
    assert len(cli.read_table(cli.LEDGER_PATH)[2]) == 3


@pytest.mark.parametrize("source,target", [
    (" cc  bca ", "CC_BCA_Terpakai"),
    ("CC_BCA", "CC_BCA_Terpakai"),
    ("jago_SEWA   rumah", "Jago_Sewa"),
    ("Jago Sewa", "Jago_Sewa"),
    ("UNKNOWN", "Unknown"),
])
def test_explicit_alias_and_normalization(cli: ModuleType, source: str, target: str) -> None:
    records = cli.read_table(cli.ACC_PATH)[2]
    assert cli.standarisasi_akun(source, records) == target


def test_unknown_explicitly_allowed_without_master_change(cli: ModuleType) -> None:
    before = Path(cli.ACC_PATH).read_bytes()
    cli.add_transaction("2026-01-03", "synthetic", "3", "Unknown", "Food")
    assert Path(cli.ACC_PATH).read_bytes() == before
    assert cli.read_table(cli.LEDGER_PATH)[2][-1][0]["Akun"] == "Unknown"


def test_bad_account_rejected_before_writes(cli: ModuleType) -> None:
    before = [Path(p).read_bytes() for p in (cli.ACC_PATH, cli.LEDGER_PATH)]
    with pytest.raises(ValueError, match="Akun tidak dikenal. Akun valid:") as error:
        cli.add_transaction("2026-01-03", "synthetic", "3", "Absent", "Food")
    assert "Synthetic" in str(error.value) and "Unknown" in str(error.value)
    assert [Path(p).read_bytes() for p in (cli.ACC_PATH, cli.LEDGER_PATH)] == before


@pytest.mark.parametrize("extra", [
    "2026-01-03,one,two,three,Food,-,Synthetic,0,7\n",
    "2026-01-03,one,two,Food,-,Synthetic,0,7\n",
])
def test_broken_rows_block_mutation_without_repair(cli: ModuleType, extra: str) -> None:
    with Path(cli.LEDGER_PATH).open("a") as stream:
        stream.write(extra)
    before = [Path(p).read_bytes() for p in (cli.ACC_PATH, cli.LEDGER_PATH)]
    with pytest.raises(ValueError, match="CSV rusak pada baris data 3"):
        cli.add_transaction("2026-01-04", "synthetic", "3", "Synthetic", "Food")
    assert [Path(p).read_bytes() for p in (cli.ACC_PATH, cli.LEDGER_PATH)] == before


@pytest.mark.parametrize("kind", ["income", "expense"])
def test_update_delete_named_fields_and_preserve_unselected(cli: ModuleType, kind: str) -> None:
    day = str(cli.datetime.date.today())
    prefix = Path(cli.LEDGER_PATH).read_bytes()
    cli.add_transaction(day, "synthetic", "11", "Synthetic", "Food", kind)
    cli.update_transaction("1", "5")
    updated = Path(cli.LEDGER_PATH).read_bytes()
    assert updated.startswith(prefix)
    last = cli.read_table(cli.LEDGER_PATH)[2][-1][0]
    assert last["Masuk" if kind == "income" else "Keluar"] == "5"
    cli.delete_transaction("1")
    assert Path(cli.LEDGER_PATH).read_bytes() == prefix
    master = cli.read_table(cli.ACC_PATH)[2]
    assert next(row["Saldo"] for row, _ in master if row["Akun"] == "Synthetic") == "100"
