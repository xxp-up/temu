from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Literal


TaskStatus = Literal["pending", "previewed", "collecting", "processing", "completed", "blocked", "failed"]


@dataclass(slots=True)
class TaskRecord:
    task_id: str
    store_id: str
    market: str
    category_template: str
    seed_input: str
    keyword_count: int
    images_per_keyword: int
    layout: str
    holiday_tag: str = ""
    publish_deadline: date | None = None
    image_mode: str = "collected_edit"
    notes: str = ""


@dataclass(slots=True)
class StoreRecord:
    store_id: str
    store_name: str
    browser_profile: str
    template_store_name: str
    warehouse_target: str
    mockup_pack_id: str
    operator_note: str = ""


@dataclass(slots=True)
class CompetitorRecord:
    market: str
    category: str
    product_url: str
    holiday_tag: str = ""
    manual_score: float | None = None
    remark: str = ""


@dataclass(slots=True)
class KeywordCandidate:
    keyword: str
    reason: str
    preview_url: str = ""
    preview_count: int = 0
    approved: bool = False


CategoryStatus = Literal["active", "inactive"]
SearchTermMode = Literal["category", "image"]
SearchTermStatus = Literal["completed", "failed"]


@dataclass(slots=True)
class ProductCategoryRecord:
    category_id: str
    category_code: str
    category_name: str
    status: CategoryStatus = "active"
    notes: str = ""
    updated_at: datetime | None = None
    spec_count: int = 0


@dataclass(slots=True)
class CategorySpecRecord:
    spec_id: str
    category_id: str
    size_label: str
    declared_price_usd: float
    reviewed_price_usd: float
    accepted_price_usd: float
    review_floor_price_usd: float
    cost_price_usd: float
    length_cm: float
    width_cm: float
    height_cm: float
    weight_kg: float
    updated_at: datetime | None = None


@dataclass(slots=True)
class SearchTermRecord:
    search_id: str
    mode: SearchTermMode
    market: str
    category_value: str
    holiday_enabled: bool
    holiday_name: str
    requested_count: int
    prompt_template: str
    rendered_prompt: str
    image_path: str = ""
    status: SearchTermStatus = "completed"
    error_message: str = ""
    created_at: datetime | None = None
    result_count: int = 0


@dataclass(slots=True)
class SearchTermResultRecord:
    result_id: str
    search_id: str
    rank: int
    english_keyword: str
    chinese_explanation: str
    subject_tag: str
    style_tag: str


@dataclass(slots=True)
class DownloadedImage:
    keyword: str
    source_url: str
    local_path: Path
    width: int = 0
    height: int = 0
    layout: str = ""
    duplicate_of: str | None = None


@dataclass(slots=True)
class DedupeResult:
    kept: list[DownloadedImage] = field(default_factory=list)
    duplicates: list[DownloadedImage] = field(default_factory=list)


@dataclass(slots=True)
class ValidationIssue:
    level: Literal["info", "warning", "error"]
    message: str
    file_name: str = ""


@dataclass(slots=True)
class TaskRunSummary:
    task_id: str
    status: TaskStatus
    current_stage: str
    manifest_path: Path | None
    updated_at: datetime
