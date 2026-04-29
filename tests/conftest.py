from __future__ import annotations

from importlib import resources

import pytest

from temu_tod_assistant.rules import RuleSet, load_rules


@pytest.fixture()
def bundled_rules() -> RuleSet:
    category = resources.files("temu_tod_assistant.assets").joinpath("category_rules.yaml")
    market = resources.files("temu_tod_assistant.assets").joinpath("market_calendar.yaml")
    with resources.as_file(category) as category_path, resources.as_file(market) as market_path:
        return load_rules(category_path, market_path)
