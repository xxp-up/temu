from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from temu_tod_assistant.config import AppConfig
from temu_tod_assistant.db import SQLiteRepository
from temu_tod_assistant.models import CompetitorRecord, StoreRecord, TaskRecord
from temu_tod_assistant.pipeline import TaskPipeline


def test_pipeline_dry_run_generates_manifest(tmp_path: Path, bundled_rules):
    config = AppConfig(
        chrome_profile_path=tmp_path / "profiles" / "chrome",
        edge_profile_path=tmp_path / "profiles" / "edge",
        download_root=tmp_path / "downloads",
        workspace_root=tmp_path,
        database_path=tmp_path / ".temu_tod.db",
        output_root=tmp_path / "output",
        dry_run=True,
    )
    repo = SQLiteRepository(config.database_path)
    try:
        repo.upsert_tasks(
            [
                TaskRecord(
                    task_id="TASK001",
                    store_id="STORE001",
                    market="us",
                    category_template="scarf",
                    seed_input="vintage floral western scarf",
                    keyword_count=3,
                    images_per_keyword=2,
                    layout="Square",
                    holiday_tag="Christmas",
                    publish_deadline=date(2026, 11, 1),
                    image_mode="both",
                    notes="test run",
                )
            ]
        )
        repo.upsert_stores(
            [
                StoreRecord(
                    store_id="STORE001",
                    store_name="demo-store",
                    browser_profile="chrome-profile",
                    template_store_name="demo-template",
                    warehouse_target="义乌",
                    mockup_pack_id="mockup-001",
                    operator_note="",
                )
            ]
        )
        repo.replace_competitors(
            [
                CompetitorRecord(
                    market="us",
                    category="scarf",
                    product_url="https://example.com/floral-boho",
                    holiday_tag="Christmas",
                    manual_score=9.0,
                    remark="floral western boho",
                )
            ]
        )
        manifest_path = TaskPipeline(config, repo, bundled_rules).run_task("TASK001", auto_approve=True, live=False)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["task_id"] == "TASK001"
        assert manifest["approved_keywords"]
        assert manifest["title_candidates"]
        assert Path(manifest["adapter_outputs"]["temu_publish_job"]).exists()
        assert (tmp_path / "output" / "TASK001" / "processed").exists()
    finally:
        repo.close()
