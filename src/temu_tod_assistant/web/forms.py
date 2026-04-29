from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from starlette.datastructures import FormData

from ..db import SQLiteRepository
from ..models import CategorySpecRecord, ProductCategoryRecord, SearchTermMode, StoreRecord, TaskRecord
from ..rules import CategoryRule, MarketRule

SeedMode = Literal["reference_image", "guided_selection"]
CategoryStatus = Literal["active", "inactive"]

LAYOUT_DEFAULTS = {
    "scarf": "Square",
    "tapestry": "Tall",
    "tablecloth": "Wide",
    "stair_runner": "Wide",
    "cosmetic_bag": "Square",
    "bath_wrap_set": "Square",
    "diatom_mat": "Any",
}


class StoreForm(BaseModel):
    store_id: str | None = None
    store_name: str
    browser_profile: str = "chrome-profile"
    template_store_name: str = ""
    warehouse_target: str = "义乌"
    mockup_pack_id: str = ""
    operator_note: str = ""

    @classmethod
    def from_form_data(cls, form: FormData) -> "StoreForm":
        return cls(
            store_id=_clean_optional(form.get("store_id")),
            store_name=str(form.get("store_name") or "").strip(),
            browser_profile=str(form.get("browser_profile") or "chrome-profile").strip(),
            template_store_name=str(form.get("template_store_name") or "").strip(),
            warehouse_target=str(form.get("warehouse_target") or "义乌").strip(),
            mockup_pack_id=str(form.get("mockup_pack_id") or "").strip(),
            operator_note=str(form.get("operator_note") or "").strip(),
        )

    def to_record(self, repository: SQLiteRepository) -> StoreRecord:
        store_id = self.store_id or repository.generate_next_store_id()
        return StoreRecord(
            store_id=store_id,
            store_name=self.store_name,
            browser_profile=self.browser_profile,
            template_store_name=self.template_store_name,
            warehouse_target=self.warehouse_target,
            mockup_pack_id=self.mockup_pack_id,
            operator_note=self.operator_note,
        )


class ProductCategoryForm(BaseModel):
    category_id: str | None = None
    category_code: str = Field(min_length=1)
    category_name: str = Field(min_length=1)
    status: CategoryStatus = "active"
    notes: str = ""

    @classmethod
    def from_form_data(cls, form: FormData) -> "ProductCategoryForm":
        return cls(
            category_id=_clean_optional(form.get("category_id")),
            category_code=str(form.get("category_code") or "").strip(),
            category_name=str(form.get("category_name") or "").strip(),
            status=str(form.get("status") or "active").strip() or "active",
            notes=str(form.get("notes") or "").strip(),
        )

    def to_record(self, repository: SQLiteRepository) -> ProductCategoryRecord:
        category_id = self.category_id or repository.generate_next_category_id()
        return ProductCategoryRecord(
            category_id=category_id,
            category_code=self.category_code,
            category_name=self.category_name,
            status=self.status,
            notes=self.notes,
        )


class CategorySpecForm(BaseModel):
    spec_id: str | None = None
    category_id: str = Field(min_length=1)
    size_label: str = Field(min_length=1)
    declared_price_usd: float = Field(ge=0)
    reviewed_price_usd: float = Field(ge=0)
    accepted_price_usd: float = Field(ge=0)
    review_floor_price_usd: float = Field(ge=0)
    cost_price_usd: float = Field(ge=0)
    length_cm: float = Field(ge=0)
    width_cm: float = Field(ge=0)
    height_cm: float = Field(ge=0)
    weight_kg: float = Field(ge=0)

    @classmethod
    def from_form_data(cls, form: FormData, category_id: str) -> "CategorySpecForm":
        return cls(
            spec_id=_clean_optional(form.get("spec_id")),
            category_id=category_id,
            size_label=str(form.get("size_label") or "").strip(),
            declared_price_usd=form.get("declared_price_usd"),
            reviewed_price_usd=form.get("reviewed_price_usd"),
            accepted_price_usd=form.get("accepted_price_usd"),
            review_floor_price_usd=form.get("review_floor_price_usd"),
            cost_price_usd=form.get("cost_price_usd"),
            length_cm=form.get("length_cm"),
            width_cm=form.get("width_cm"),
            height_cm=form.get("height_cm"),
            weight_kg=form.get("weight_kg"),
        )

    def to_record(self, repository: SQLiteRepository) -> CategorySpecRecord:
        spec_id = self.spec_id or repository.generate_next_spec_id()
        return CategorySpecRecord(
            spec_id=spec_id,
            category_id=self.category_id,
            size_label=self.size_label,
            declared_price_usd=self.declared_price_usd,
            reviewed_price_usd=self.reviewed_price_usd,
            accepted_price_usd=self.accepted_price_usd,
            review_floor_price_usd=self.review_floor_price_usd,
            cost_price_usd=self.cost_price_usd,
            length_cm=self.length_cm,
            width_cm=self.width_cm,
            height_cm=self.height_cm,
            weight_kg=self.weight_kg,
        )


class SearchTermForm(BaseModel):
    mode: SearchTermMode = "category"
    market: str = Field(min_length=1)
    category_value: str = ""
    manual_category_value: str = ""
    holiday_enabled: bool = False
    holiday_name: str = ""
    requested_count: int = Field(ge=1, le=12)
    prompt_template: str = Field(min_length=1)

    @classmethod
    def from_form_data(cls, form: FormData) -> "SearchTermForm":
        return cls(
            mode=str(form.get("mode") or "category").strip() or "category",
            market=str(form.get("market") or "").strip(),
            category_value=str(form.get("category_value") or "").strip(),
            manual_category_value=str(form.get("manual_category_value") or "").strip(),
            holiday_enabled=bool(form.get("holiday_enabled")),
            holiday_name=str(form.get("holiday_name") or "").strip(),
            requested_count=int(form.get("requested_count") or 6),
            prompt_template=str(form.get("prompt_template") or "").strip(),
        )

    @model_validator(mode="after")
    def validate_mode_specific_fields(self) -> "SearchTermForm":
        if self.mode == "category" and not self.category_value:
            raise ValueError("类目模式必须选择商品类目。")
        if self.mode == "image" and not self.manual_category_value:
            raise ValueError("图片模式必须手填商品类目。")
        if self.holiday_enabled and not self.holiday_name:
            raise ValueError("开启节日模式后必须选择一个具体节日。")
        return self

    def resolved_category_value(self) -> str:
        return self.manual_category_value if self.mode == "image" else self.category_value


class TaskWizardForm(BaseModel):
    store_id: str = Field(min_length=1)
    market: str = Field(default="us", min_length=1)
    category_template: str = Field(min_length=1)
    holiday_tag: str = ""
    seed_mode: SeedMode = "guided_selection"
    seed_image: str = ""
    subject_tags: list[str] = Field(default_factory=list)
    style_tags: list[str] = Field(default_factory=list)
    keyword_count: int = 3
    images_per_keyword: int = 2
    layout: str = ""
    image_mode: str = "both"
    publish_deadline: date | None = None
    notes: str = ""
    approved_keywords: list[str] = Field(default_factory=list)
    run_mode: str = "preview_then_run"

    @classmethod
    def from_form_data(cls, form: FormData) -> "TaskWizardForm":
        publish_deadline_raw = str(form.get("publish_deadline") or "").strip()
        publish_deadline = date.fromisoformat(publish_deadline_raw) if publish_deadline_raw else None
        return cls(
            store_id=str(form.get("store_id") or "").strip(),
            market=str(form.get("market") or "us").strip() or "us",
            category_template=str(form.get("category_template") or "").strip(),
            holiday_tag=str(form.get("holiday_tag") or "").strip(),
            seed_mode=str(form.get("seed_mode") or "guided_selection").strip() or "guided_selection",
            seed_image=str(getattr(form.get("seed_image"), "filename", "") or "").strip(),
            subject_tags=_get_list(form, "subject_tags"),
            style_tags=_get_list(form, "style_tags"),
            keyword_count=int(form.get("keyword_count") or 3),
            images_per_keyword=int(form.get("images_per_keyword") or 2),
            layout=str(form.get("layout") or "").strip(),
            image_mode=str(form.get("image_mode") or "both").strip() or "both",
            publish_deadline=publish_deadline,
            notes=str(form.get("notes") or "").strip(),
            approved_keywords=_get_list(form, "approved_keywords"),
            run_mode=str(form.get("run_mode") or "preview_then_run").strip() or "preview_then_run",
        )

    def resolved_layout(self) -> str:
        return self.layout or LAYOUT_DEFAULTS.get(self.category_template, "Any")

    def resolved_publish_deadline(self, market_rule: MarketRule, reference_date: date | None = None) -> date:
        if self.publish_deadline:
            return self.publish_deadline
        today = reference_date or date.today()
        if self.holiday_tag:
            holiday = next((item for item in market_rule.holiday_windows if item.name.lower() == self.holiday_tag.lower()), None)
            if holiday is not None:
                holiday_date = date(today.year, *map(int, holiday.month_day.split("-")))
                if holiday_date < today:
                    holiday_date = date(today.year + 1, *map(int, holiday.month_day.split("-")))
                return holiday_date - timedelta(days=30)
        return today + timedelta(days=30)

    def resolved_seed_input(self, category_rule: CategoryRule, uploaded_path: Path | None = None) -> str:
        if self.seed_mode == "reference_image" and uploaded_path is not None:
            return str(uploaded_path)
        pieces = [*self.subject_tags, *self.style_tags]
        if self.holiday_tag:
            pieces.append(self.holiday_tag)
        if not pieces:
            pieces.extend(category_rule.sample_subjects[:1])
            pieces.extend(category_rule.sample_styles[:1])
        return " ".join(pieces).strip()

    def to_task_record(
        self,
        task_id: str,
        category_rule: CategoryRule,
        market_rule: MarketRule,
        uploaded_path: Path | None = None,
    ) -> TaskRecord:
        return TaskRecord(
            task_id=task_id,
            store_id=self.store_id,
            market=market_rule.key,
            category_template=category_rule.key,
            seed_input=self.resolved_seed_input(category_rule, uploaded_path),
            keyword_count=self.keyword_count or 3,
            images_per_keyword=self.images_per_keyword or 2,
            layout=self.resolved_layout(),
            holiday_tag=self.holiday_tag,
            publish_deadline=self.resolved_publish_deadline(market_rule),
            image_mode=self.image_mode or "both",
            notes=self.notes,
        )


def slugify_filename(name: str) -> str:
    stem = Path(name).stem
    suffix = Path(name).suffix.lower() or ".png"
    ascii_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", stem).strip("-").lower()
    return f"{ascii_name or 'seed'}{suffix}"


def _get_list(form: FormData, key: str) -> list[str]:
    values = [str(item).strip() for item in form.getlist(key) if str(item).strip()]
    if len(values) == 1 and "," in values[0]:
        values = [part.strip() for part in values[0].split(",") if part.strip()]
    return values


def _clean_optional(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None
