from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(slots=True)
class CategoryRule:
    key: str
    display_name: str
    aliases: list[str] = field(default_factory=list)
    sample_subjects: list[str] = field(default_factory=list)
    sample_styles: list[str] = field(default_factory=list)
    banned_materials: list[str] = field(default_factory=list)
    banned_features: list[str] = field(default_factory=list)
    title_remove_words: list[str] = field(default_factory=list)
    title_templates: list[str] = field(default_factory=list)
    size_image_index: int | None = None
    carousel_ratio: str = "1:1"
    carousel_width: int = 800
    carousel_min_height: int = 800
    carousel_max_size_mb: int = 2
    shipping_ratio: str = "1:1"
    sku_preview_must_not_use_dimension: bool = True
    mockup_notes: list[str] = field(default_factory=list)
    special_warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class HolidayWindow:
    name: str
    month_day: str
    lead_days: int
    suggested_tags: list[str] = field(default_factory=list)


@dataclass(slots=True)
class MarketRule:
    key: str
    display_name: str
    aliases: list[str] = field(default_factory=list)
    style_notes: list[str] = field(default_factory=list)
    holiday_windows: list[HolidayWindow] = field(default_factory=list)


class RuleSet:
    def __init__(self, categories: list[CategoryRule], markets: list[MarketRule]) -> None:
        self.categories = categories
        self.markets = markets
        self._category_lookup = {}
        for rule in categories:
            self._category_lookup[rule.key.lower()] = rule
            self._category_lookup[rule.display_name.lower()] = rule
            for alias in rule.aliases:
                self._category_lookup[alias.lower()] = rule
        self._market_lookup = {market.key.lower(): market for market in markets}
        self._market_lookup.update({market.display_name.lower(): market for market in markets})
        for market in markets:
            for alias in market.aliases:
                self._market_lookup[alias.lower()] = market

    def resolve_category(self, value: str) -> CategoryRule:
        key = value.strip().lower()
        if key not in self._category_lookup:
            raise KeyError(f"Unknown category template: {value}")
        return self._category_lookup[key]

    def resolve_market(self, value: str) -> MarketRule:
        key = value.strip().lower()
        if key not in self._market_lookup:
            raise KeyError(f"Unknown market: {value}")
        return self._market_lookup[key]


def load_rules(category_path: Path, market_path: Path) -> RuleSet:
    with category_path.open("r", encoding="utf-8") as file:
        category_raw: dict[str, Any] = yaml.safe_load(file) or {}
    with market_path.open("r", encoding="utf-8") as file:
        market_raw: dict[str, Any] = yaml.safe_load(file) or {}

    categories = [
        CategoryRule(
            key=key,
            display_name=str(value["display_name"]),
            aliases=list(value.get("aliases", [])),
            sample_subjects=list(value.get("sample_subjects", [])),
            sample_styles=list(value.get("sample_styles", [])),
            banned_materials=list(value.get("banned_materials", [])),
            banned_features=list(value.get("banned_features", [])),
            title_remove_words=list(value.get("title_remove_words", [])),
            title_templates=list(value.get("title_templates", [])),
            size_image_index=value.get("size_image_index"),
            carousel_ratio=str(value.get("carousel_ratio", "1:1")),
            carousel_width=int(value.get("carousel_width", 800)),
            carousel_min_height=int(value.get("carousel_min_height", 800)),
            carousel_max_size_mb=int(value.get("carousel_max_size_mb", 2)),
            shipping_ratio=str(value.get("shipping_ratio", "1:1")),
            sku_preview_must_not_use_dimension=bool(value.get("sku_preview_must_not_use_dimension", True)),
            mockup_notes=list(value.get("mockup_notes", [])),
            special_warnings=list(value.get("special_warnings", [])),
        )
        for key, value in category_raw.items()
    ]
    markets = [
        MarketRule(
            key=key,
            display_name=str(value["display_name"]),
            aliases=list(value.get("aliases", [])),
            style_notes=list(value.get("style_notes", [])),
            holiday_windows=[
                HolidayWindow(
                    name=str(item["name"]),
                    month_day=str(item["month_day"]),
                    lead_days=int(item.get("lead_days", 30)),
                    suggested_tags=list(item.get("suggested_tags", [])),
                )
                for item in value.get("holiday_windows", [])
            ],
        )
        for key, value in market_raw.items()
    ]
    return RuleSet(categories, markets)


def parse_ratio(value: str) -> tuple[int, int]:
    left, right = value.split(":")
    return int(left), int(right)
