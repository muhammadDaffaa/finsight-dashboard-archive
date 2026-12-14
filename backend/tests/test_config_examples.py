"""Checked-in configuration examples are anonymous and schema-compatible."""

from pathlib import Path

import yaml

from ledger_parser.csv_layer import AccountsConfig, CategoryConfig

CONFIG = Path(__file__).resolve().parents[1] / "config"


def test_anonymous_account_example_matches_schema() -> None:
    config = AccountsConfig.model_validate(
        yaml.safe_load((CONFIG / "accounts.example.yaml").read_text(encoding="utf-8"))
    )
    assert set(config.accounts) == {"A1", "A2"}
    assert set(config.aliases.values()) <= config.accounts.keys()
    assert config.accounts["A2"].role == "remaining_limit"
    assert not config.accounts["A2"].include_net_worth
    assert all(rule.role != "debt" for rule in config.accounts.values())


def test_anonymous_category_example_matches_schema() -> None:
    config = CategoryConfig.model_validate(
        yaml.safe_load((CONFIG / "category_map.example.yaml").read_text(encoding="utf-8"))
    )
    assert set(config.categories.values()) == {
        "income", "expense", "transfer", "adjustment", "allocation", "debt_payment",
    }
    assert config.payment_methods == {"cash": "cash"}
    assert config.categories["correction"] == "adjustment"
    assert config.categories["Financial Allocation"] == "allocation"
    assert set(config.aliases.values()) <= config.categories.keys()
