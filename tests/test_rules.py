from temu_tod_assistant.rules import parse_ratio


def test_category_alias_resolution(bundled_rules):
    assert bundled_rules.resolve_category("方巾").key == "scarf"
    assert bundled_rules.resolve_category("stair runner").key == "stair_runner"


def test_market_alias_resolution(bundled_rules):
    assert bundled_rules.resolve_market("美区").key == "us"
    assert bundled_rules.resolve_market("EU").key == "eu"


def test_parse_ratio():
    assert parse_ratio("4:1") == (4, 1)
