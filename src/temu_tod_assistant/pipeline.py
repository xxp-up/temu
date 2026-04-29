from __future__ import annotations

from pathlib import Path
from dataclasses import asdict

from rich.console import Console
from rich.table import Table

from .adapters.collector import MJCollector
from .adapters.desktop import FangGuoAdapter, ImageManagerAdapter, TemuManagerAdapter, TumeAdapter
from .config import AppConfig
from .db import SQLiteRepository
from .models import KeywordCandidate
from .rules import RuleSet
from .services.ai import HeuristicAIProvider
from .services.dedupe import DedupeService
from .services.publish_pack import PublishPackService
from .services.seasonal import SeasonalPlanner
from .services.validators import ImageValidator


class TaskPipeline:
    def __init__(self, config: AppConfig, repository: SQLiteRepository, rules: RuleSet, console: Console | None = None) -> None:
        self.config = config
        self.repository = repository
        self.rules = rules
        self.console = console or Console()
        self.ai = HeuristicAIProvider(config.ai_provider)
        self.collector = MJCollector(config)
        self.dedupe = DedupeService()
        self.validator = ImageValidator()
        self.publish_pack = PublishPackService()

    def run_task(self, task_id: str, auto_approve: bool = False, live: bool = False) -> Path:
        original_dry_run = self.config.dry_run
        if live:
            self.config.dry_run = False
        try:
            task = self.repository.get_task(task_id)
            store = self.repository.get_store(task.store_id)
            category_rule = self.rules.resolve_category(task.category_template)
            market_rule = self.rules.resolve_market(task.market)
            competitors = self.repository.get_competitors(task.market, category_rule.key)
            directories = self.publish_pack.ensure_task_directories(self.config.resolved_output_root, task.task_id)

            self.repository.update_task_state(task.task_id, "previewed", "keyword_generation")
            self.repository.log_event(task.task_id, "keyword_generation", "info", "Generating keyword candidates")
            keyword_candidates = self.repository.get_keyword_candidates(task.task_id)
            if not keyword_candidates:
                keyword_candidates = self.ai.generate_keyword_candidates(task, category_rule, market_rule, competitors)
            keyword_candidates = self._attach_preview_results(keyword_candidates)
            self.repository.save_keyword_candidates(task.task_id, keyword_candidates)

            approved_keywords = self.repository.get_approved_keywords(task.task_id)
            if not approved_keywords:
                approved_keywords = self._select_keywords(task.task_id, keyword_candidates, task.keyword_count, auto_approve)
                self.repository.approve_keywords(task.task_id, approved_keywords)
                keyword_candidates = self._mark_approved(keyword_candidates, approved_keywords)
                self.repository.save_keyword_candidates(task.task_id, keyword_candidates)

            self.repository.update_task_state(task.task_id, "collecting", "image_collection")
            downloads = []
            browser = "edge" if "edge" in store.browser_profile.lower() else "chrome"
            for keyword in approved_keywords:
                batch = self.collector.collect_images(keyword, task.images_per_keyword, task.layout or self.config.default_layout, directories.raw, browser=browser)
                downloads.extend(batch)
                self.repository.log_event(task.task_id, "image_collection", "info", f"Collected {len(batch)} images for keyword '{keyword}'")

            self.repository.update_task_state(task.task_id, "processing", "dedupe_and_validation")
            dedupe_result = self.dedupe.dedupe_downloads(downloads, directories.deduped, self.config.dedupe_threshold)
            processed_images = self.dedupe.materialize_processed_images(dedupe_result, directories.processed)
            validation_issues = self.validator.validate_processed_images(directories.processed, category_rule)

            title_candidates = self.ai.generate_title_candidates(task, category_rule, market_rule, approved_keywords)
            image_drafts = self.ai.generate_image_drafts(task, category_rule, approved_keywords)
            seasonal_plan = SeasonalPlanner().build_task_plan(task, market_rule, category_rule)

            self.publish_pack.write_json(directories.ai_drafts / "keyword_candidates.json", [asdict(candidate) for candidate in keyword_candidates])
            self.publish_pack.write_json(directories.ai_drafts / "title_candidates.json", {"titles": title_candidates})
            self.publish_pack.write_text_lines(directories.ai_drafts / "title_candidates.txt", title_candidates)
            self.publish_pack.write_json(directories.ai_drafts / "image_drafts.json", image_drafts)
            self.publish_pack.write_json(directories.ai_drafts / "seasonal_plan.json", seasonal_plan)

            image_manager_job = ImageManagerAdapter(self.config.image_manager_path).build_job(directories.publish_pack, task, category_rule, directories.processed)
            tume_queue = TumeAdapter(self.config.tume_path).build_queue(directories.publish_pack, task, directories.processed)
            temu_publish_job = TemuManagerAdapter(self.config.temu_tool_path).build_publish_job(
                directories.publish_pack, task, store, category_rule, directories.processed, title_candidates
            )
            fangguo_stub = FangGuoAdapter(self.config.fangguo_path).build_shipping_stub(directories.publish_pack, task, store)
            adapter_outputs = {
                "image_manager_job": str(image_manager_job),
                "tume_queue": str(tume_queue),
                "temu_publish_job": str(temu_publish_job),
                "fangguo_stub": str(fangguo_stub),
            }

            manifest = self.publish_pack.build_manifest(
                task=task,
                keyword_candidates=keyword_candidates,
                approved_keywords=approved_keywords,
                title_candidates=title_candidates,
                image_drafts=image_drafts,
                seasonal_plan=seasonal_plan,
                validation_issues=validation_issues,
                adapter_outputs=adapter_outputs,
            )
            manifest_path = self.publish_pack.write_json(directories.root / "manifest.json", manifest)
            summary_path = self.publish_pack.write_json(
                directories.logs / "run_summary.json",
                {
                    "task_id": task.task_id,
                    "downloaded": len(downloads),
                    "deduped_kept": len(dedupe_result.kept),
                    "duplicates": len(dedupe_result.duplicates),
                    "processed_images": len(processed_images),
                    "validation_issue_count": len(validation_issues),
                },
            )
            self.repository.log_event(task.task_id, "completed", "info", "Task completed", {"manifest_path": str(manifest_path), "summary_path": str(summary_path)})
            self.repository.update_task_state(task.task_id, "completed", "completed", manifest_path)
            return manifest_path
        finally:
            self.config.dry_run = original_dry_run

    def _attach_preview_results(self, candidates: list[KeywordCandidate]) -> list[KeywordCandidate]:
        previewed: list[KeywordCandidate] = []
        for candidate in candidates:
            result = self.collector.preview_keyword(candidate.keyword)
            previewed.append(
                KeywordCandidate(
                    keyword=candidate.keyword,
                    reason=candidate.reason,
                    preview_url=result.preview_url,
                    preview_count=result.preview_count,
                    approved=candidate.approved,
                )
            )
        return previewed

    def _select_keywords(self, task_id: str, candidates: list[KeywordCandidate], keyword_count: int, auto_approve: bool) -> list[str]:
        if auto_approve:
            approved = [candidate.keyword for candidate in candidates[: max(1, keyword_count)]]
            self.repository.log_event(task_id, "keyword_approval", "info", "Auto-approved keywords", {"approved": approved})
            return approved

        table = Table(title=f"Keyword preview for {task_id}")
        table.add_column("#")
        table.add_column("Keyword")
        table.add_column("Preview Count")
        table.add_column("Preview URL")
        for index, candidate in enumerate(candidates, start=1):
            table.add_row(str(index), candidate.keyword, str(candidate.preview_count), candidate.preview_url)
        self.console.print(table)
        raw = self.console.input("Enter keyword indexes to approve (comma separated): ").strip()
        indexes = [int(part) for part in raw.split(",") if part.strip().isdigit()]
        approved = [candidates[index - 1].keyword for index in indexes if 1 <= index <= len(candidates)]
        if not approved:
            approved = [candidate.keyword for candidate in candidates[: max(1, keyword_count)]]
        self.repository.log_event(task_id, "keyword_approval", "info", "Manual keyword selection completed", {"approved": approved})
        return approved

    def _mark_approved(self, candidates: list[KeywordCandidate], approved_keywords: list[str]) -> list[KeywordCandidate]:
        approved_set = set(approved_keywords)
        return [
            KeywordCandidate(
                keyword=item.keyword,
                reason=item.reason,
                preview_url=item.preview_url,
                preview_count=item.preview_count,
                approved=item.keyword in approved_set,
            )
            for item in candidates
        ]
