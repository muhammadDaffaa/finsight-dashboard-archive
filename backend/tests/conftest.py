"""Shared pytest fixtures for Finsight backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from ledger_parser.models import ValidationIssue


@pytest.fixture
def issues() -> list[ValidationIssue]:
    """Accumulator list for parser issues/warnings."""
    return []


@pytest.fixture
def csv_api_vault(tmp_path: Path) -> Path:
    """Minimal required CSV registry; endpoint tests must not fall back to markdown."""
    (tmp_path / "transactions").mkdir(exist_ok=True)
    (tmp_path / "assets").mkdir(exist_ok=True)
    (tmp_path / "transactions/master_ledger.csv").write_text(
        "Tanggal,Keterangan,Kategori,Subkategori,Akun,Masuk,Keluar\n",
    )
    (tmp_path / "assets/master_accounts.csv").write_text(
        "Akun,Saldo,Terakhir_Update,Keterangan\n",
    )
    (tmp_path / "config").mkdir()
    (tmp_path / "config/accounts.yaml").write_text("schema_version: 1\naccounts: {}\n")
    (tmp_path / "config/category_map.yaml").write_bytes(
        (Path(__file__).resolve().parents[1] / "config/category_map.example.yaml").read_bytes(),
    )
    return tmp_path
