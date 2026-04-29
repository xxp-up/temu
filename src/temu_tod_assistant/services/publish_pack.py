from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..models import KeywordCandidate, TaskRecord, ValidationIssue


@dataclass(slots=True)
class TaskDirectories:
    root: Path
    raw: Path
    deduped: Path
    processed: Path
    ai_drafts: Path
    publish_pack: Path
    logs: Path


class PublishPackService:
    def ensure_task_directories(self, output_root: Path, task_id: str) -> TaskDirectories:
        root = output_root / task_id
        directories = TaskDirectories(
            root=root,
            raw=root / "raw",
            deduped=root / "deduped",
            processed=root / "processed",
            ai_drafts=root / "ai_drafts",
            publish_pack=root / "publish_pack",
            logs=root / "logs",
        )
        for path in asdict(directories).values():
            Path(path).mkdir(parents=True, exist_ok=True)
        return directories

    def write_json(self, path: Path, payload: object) -> Path:
        with path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
        return path

    def write_text_lines(self, path: Path, lines: list[str]) -> Path:
        with path.open("w", encoding="utf-8") as file:
            for line in lines:
                file.write(f"{line}\n")
        return path

    def build_manifest(
        self,
        task: TaskRecord,
        keyword_candidates: list[KeywordCandidate],
        approved_keywords: list[str],
        title_candidates: list[str],
        image_drafts: list[dict[str, str]],
        seasonal_plan: dict[str, object],
        validation_issues: list[ValidationIssue],
        adapter_outputs: dict[str, str],
    ) -> dict[str, object]:
        return {
            "task_id": task.task_id,
            "store_id": task.store_id,
            "market": task.market,
            "category_template": task.category_template,
            "seed_input": task.seed_input,
            "keyword_candidates": [
                {
                    "keyword": item.keyword,
                    "reason": item.reason,
                    "preview_url": item.preview_url,
                    "preview_count": item.preview_count,
                    "approved": item.approved,
                }
                for item in keyword_candidates
            ],
            "approved_keywords": approved_keywords,
            "title_candidates": title_candidates,
            "image_drafts": image_drafts,
            "seasonal_plan": seasonal_plan,
            "validation_issues": [asdict(issue) for issue in validation_issues],
            "adapter_outputs": adapter_outputs,
            "final_review_status": "pending_manual_review",
            "created_at": datetime.now(UTC).isoformat(),
        }
