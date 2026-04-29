from __future__ import annotations

import csv
from pathlib import Path

try:
    from pywinauto.application import Application
except ImportError:  # pragma: no cover - optional in tests
    Application = None

from ..models import StoreRecord, TaskRecord
from ..rules import CategoryRule


class DesktopToolAdapter:
    def __init__(self, executable_path: Path | None) -> None:
        self.executable_path = executable_path

    def launch(self) -> bool:
        if self.executable_path is None or not self.executable_path.exists() or Application is None:
            return False
        Application(backend="uia").start(str(self.executable_path))
        return True


class ImageManagerAdapter(DesktopToolAdapter):
    def build_job(self, output_dir: Path, task: TaskRecord, category_rule: CategoryRule, processed_dir: Path) -> Path:
        path = output_dir / "image_manager_job.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["task_id", "category", "processed_dir", "rename_mode", "notes"])
            writer.writerow([task.task_id, category_rule.display_name, str(processed_dir), "sequence", "图管家去重整理/改尺寸/序号命名"])
        return path


class TumeAdapter(DesktopToolAdapter):
    def build_queue(self, output_dir: Path, task: TaskRecord, processed_dir: Path) -> Path:
        path = output_dir / "tume_queue.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["task_id", "image_path", "status"])
            for image in sorted(processed_dir.glob("*")):
                if image.is_file():
                    writer.writerow([task.task_id, str(image), "pending_review"])
        return path


class TemuManagerAdapter(DesktopToolAdapter):
    def build_publish_job(
        self,
        output_dir: Path,
        task: TaskRecord,
        store: StoreRecord,
        category_rule: CategoryRule,
        processed_dir: Path,
        title_candidates: list[str],
    ) -> Path:
        path = output_dir / "temu_publish_job.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(
                [
                    "task_id",
                    "store_id",
                    "template_store_name",
                    "category",
                    "image_dir",
                    "title_primary",
                    "title_backup_1",
                    "title_backup_2",
                    "warehouse_target",
                ]
            )
            writer.writerow(
                [
                    task.task_id,
                    store.store_id,
                    store.template_store_name,
                    category_rule.display_name,
                    str(processed_dir),
                    title_candidates[0] if title_candidates else "",
                    title_candidates[1] if len(title_candidates) > 1 else "",
                    title_candidates[2] if len(title_candidates) > 2 else "",
                    store.warehouse_target,
                ]
            )
        return path


class FangGuoAdapter(DesktopToolAdapter):
    def build_shipping_stub(self, output_dir: Path, task: TaskRecord, store: StoreRecord) -> Path:
        path = output_dir / "fangguo_stub.csv"
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["task_id", "store_id", "warehouse_target", "operator_note"])
            writer.writerow([task.task_id, store.store_id, store.warehouse_target, store.operator_note])
        return path
