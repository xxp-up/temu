from __future__ import annotations

from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook, load_workbook

from .models import CompetitorRecord, StoreRecord, TaskRecord

TASK_HEADERS = [
    "task_id",
    "store_id",
    "market",
    "category_template",
    "seed_image_path|seed_prompt",
    "keyword_count",
    "images_per_keyword",
    "layout",
    "holiday_tag",
    "publish_deadline",
    "image_mode",
    "notes",
]
STORE_HEADERS = [
    "store_id",
    "store_name",
    "browser_profile",
    "template_store_name",
    "warehouse_target",
    "mockup_pack_id",
    "operator_note",
]
COMPETITOR_HEADERS = [
    "market",
    "category",
    "product_url",
    "holiday_tag",
    "manual_score",
    "remark",
]


def create_workbook(path: Path, headers: list[str]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"
    sheet.append(headers)
    workbook.save(path)


def ensure_templates(tasks_path: Path, stores_path: Path, competitors_path: Path) -> None:
    if not tasks_path.exists():
        create_workbook(tasks_path, TASK_HEADERS)
    if not stores_path.exists():
        create_workbook(stores_path, STORE_HEADERS)
    if not competitors_path.exists():
        create_workbook(competitors_path, COMPETITOR_HEADERS)


def _read_rows(path: Path) -> tuple[list[str], list[tuple]]:
    workbook = load_workbook(path)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return [], []
    headers = [str(value).strip() if value is not None else "" for value in rows[0]]
    return headers, rows[1:]


def load_tasks(path: Path) -> list[TaskRecord]:
    headers, rows = _read_rows(path)
    missing = [header for header in TASK_HEADERS if header not in headers]
    if missing:
        raise ValueError(f"tasks.xlsx missing required columns: {', '.join(missing)}")
    index = {header: headers.index(header) for header in headers}
    tasks: list[TaskRecord] = []
    for row in rows:
        if not any(row):
            continue
        deadline_raw = row[index["publish_deadline"]]
        deadline = None
        if isinstance(deadline_raw, date):
            deadline = deadline_raw
        elif deadline_raw:
            deadline = date.fromisoformat(str(deadline_raw))
        tasks.append(
            TaskRecord(
                task_id=str(row[index["task_id"]]).strip(),
                store_id=str(row[index["store_id"]]).strip(),
                market=str(row[index["market"]]).strip(),
                category_template=str(row[index["category_template"]]).strip(),
                seed_input=str(row[index["seed_image_path|seed_prompt"]]).strip(),
                keyword_count=int(row[index["keyword_count"]] or 0),
                images_per_keyword=int(row[index["images_per_keyword"]] or 0),
                layout=str(row[index["layout"]] or "").strip(),
                holiday_tag=str(row[index["holiday_tag"]] or "").strip(),
                publish_deadline=deadline,
                image_mode=str(row[index["image_mode"]] or "").strip(),
                notes=str(row[index["notes"]] or "").strip(),
            )
        )
    return tasks


def load_stores(path: Path) -> list[StoreRecord]:
    headers, rows = _read_rows(path)
    missing = [header for header in STORE_HEADERS if header not in headers]
    if missing:
        raise ValueError(f"stores.xlsx missing required columns: {', '.join(missing)}")
    index = {header: headers.index(header) for header in headers}
    stores: list[StoreRecord] = []
    for row in rows:
        if not any(row):
            continue
        stores.append(
            StoreRecord(
                store_id=str(row[index["store_id"]]).strip(),
                store_name=str(row[index["store_name"]]).strip(),
                browser_profile=str(row[index["browser_profile"]] or "").strip(),
                template_store_name=str(row[index["template_store_name"]] or "").strip(),
                warehouse_target=str(row[index["warehouse_target"]] or "").strip(),
                mockup_pack_id=str(row[index["mockup_pack_id"]] or "").strip(),
                operator_note=str(row[index["operator_note"]] or "").strip(),
            )
        )
    return stores


def load_competitors(path: Path) -> list[CompetitorRecord]:
    headers, rows = _read_rows(path)
    missing = [header for header in COMPETITOR_HEADERS if header not in headers]
    if missing:
        raise ValueError(f"competitors.xlsx missing required columns: {', '.join(missing)}")
    index = {header: headers.index(header) for header in headers}
    competitors: list[CompetitorRecord] = []
    for row in rows:
        if not any(row):
            continue
        manual_score = row[index["manual_score"]]
        competitors.append(
            CompetitorRecord(
                market=str(row[index["market"]]).strip(),
                category=str(row[index["category"]]).strip(),
                product_url=str(row[index["product_url"]]).strip(),
                holiday_tag=str(row[index["holiday_tag"]] or "").strip(),
                manual_score=float(manual_score) if manual_score not in (None, "") else None,
                remark=str(row[index["remark"]] or "").strip(),
            )
        )
    return competitors


def append_rows(path: Path, rows: Iterable[dict[str, object]], headers: list[str]) -> None:
    workbook = load_workbook(path)
    sheet = workbook.active
    for row in rows:
        sheet.append([row.get(header, "") for header in headers])
    workbook.save(path)


def task_to_row(task: TaskRecord) -> dict[str, object]:
    data = asdict(task)
    return {
        "task_id": data["task_id"],
        "store_id": data["store_id"],
        "market": data["market"],
        "category_template": data["category_template"],
        "seed_image_path|seed_prompt": data["seed_input"],
        "keyword_count": data["keyword_count"],
        "images_per_keyword": data["images_per_keyword"],
        "layout": data["layout"],
        "holiday_tag": data["holiday_tag"],
        "publish_deadline": data["publish_deadline"].isoformat() if data["publish_deadline"] else "",
        "image_mode": data["image_mode"],
        "notes": data["notes"],
    }
