from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from .models import (
    CategorySpecRecord,
    CompetitorRecord,
    KeywordCandidate,
    ProductCategoryRecord,
    SearchTermRecord,
    SearchTermResultRecord,
    StoreRecord,
    TaskRecord,
    TaskRunSummary,
)


class DuplicateCategoryCodeError(ValueError):
    """Raised when a category code already exists on another record."""


class SQLiteRepository:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self.connection.close()

    @staticmethod
    def _utc_now_iso() -> str:
        return datetime.now(UTC).isoformat()

    def _init_schema(self) -> None:
        cursor = self.connection.cursor()
        cursor.executescript(
            """
            create table if not exists tasks (
                task_id text primary key,
                store_id text not null,
                market text not null,
                category_template text not null,
                seed_input text not null,
                keyword_count integer not null,
                images_per_keyword integer not null,
                layout text not null,
                holiday_tag text,
                publish_deadline text,
                image_mode text not null,
                notes text,
                updated_at text not null
            );

            create table if not exists stores (
                store_id text primary key,
                store_name text not null,
                browser_profile text,
                template_store_name text,
                warehouse_target text,
                mockup_pack_id text,
                operator_note text,
                updated_at text not null
            );

            create table if not exists competitors (
                id integer primary key autoincrement,
                market text not null,
                category text not null,
                product_url text not null,
                holiday_tag text,
                manual_score real,
                remark text,
                updated_at text not null
            );

            create table if not exists task_state (
                task_id text primary key,
                status text not null,
                current_stage text not null,
                manifest_path text,
                updated_at text not null
            );

            create table if not exists task_events (
                id integer primary key autoincrement,
                task_id text not null,
                stage text not null,
                level text not null,
                message text not null,
                payload_json text,
                created_at text not null
            );

            create table if not exists keyword_candidates (
                task_id text not null,
                keyword text not null,
                reason text not null,
                preview_url text,
                preview_count integer default 0,
                approved integer default 0,
                primary key (task_id, keyword)
            );

            create table if not exists product_categories (
                category_id text primary key,
                category_code text not null unique collate nocase,
                category_name text not null,
                status text not null,
                notes text,
                updated_at text not null
            );

            create table if not exists category_specs (
                spec_id text primary key,
                category_id text not null,
                size_label text not null,
                declared_price_usd real not null,
                reviewed_price_usd real not null,
                accepted_price_usd real not null,
                review_floor_price_usd real not null,
                cost_price_usd real not null,
                length_cm real not null,
                width_cm real not null,
                height_cm real not null,
                weight_kg real not null,
                updated_at text not null
            );

            create table if not exists search_terms (
                search_id text primary key,
                mode text not null,
                market text not null,
                category_value text not null,
                holiday_enabled integer not null,
                holiday_name text,
                requested_count integer not null,
                prompt_template text not null,
                rendered_prompt text not null,
                image_path text,
                status text not null,
                error_message text,
                created_at text not null
            );

            create table if not exists search_term_results (
                result_id text primary key,
                search_id text not null,
                rank integer not null,
                english_keyword text not null,
                chinese_explanation text not null,
                subject_tag text not null,
                style_tag text not null
            );

            create index if not exists idx_category_specs_category_id on category_specs(category_id);
            create index if not exists idx_search_term_results_search_id on search_term_results(search_id);
            """
        )
        self.connection.commit()

    def upsert_tasks(self, tasks: list[TaskRecord]) -> None:
        now = self._utc_now_iso()
        self.connection.executemany(
            """
            insert into tasks (
                task_id, store_id, market, category_template, seed_input, keyword_count,
                images_per_keyword, layout, holiday_tag, publish_deadline, image_mode, notes, updated_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(task_id) do update set
                store_id=excluded.store_id,
                market=excluded.market,
                category_template=excluded.category_template,
                seed_input=excluded.seed_input,
                keyword_count=excluded.keyword_count,
                images_per_keyword=excluded.images_per_keyword,
                layout=excluded.layout,
                holiday_tag=excluded.holiday_tag,
                publish_deadline=excluded.publish_deadline,
                image_mode=excluded.image_mode,
                notes=excluded.notes,
                updated_at=excluded.updated_at
            """,
            [
                (
                    task.task_id,
                    task.store_id,
                    task.market,
                    task.category_template,
                    task.seed_input,
                    task.keyword_count,
                    task.images_per_keyword,
                    task.layout,
                    task.holiday_tag,
                    task.publish_deadline.isoformat() if task.publish_deadline else None,
                    task.image_mode,
                    task.notes,
                    now,
                )
                for task in tasks
            ],
        )
        self.connection.commit()

    def upsert_stores(self, stores: list[StoreRecord]) -> None:
        now = self._utc_now_iso()
        self.connection.executemany(
            """
            insert into stores (
                store_id, store_name, browser_profile, template_store_name, warehouse_target,
                mockup_pack_id, operator_note, updated_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(store_id) do update set
                store_name=excluded.store_name,
                browser_profile=excluded.browser_profile,
                template_store_name=excluded.template_store_name,
                warehouse_target=excluded.warehouse_target,
                mockup_pack_id=excluded.mockup_pack_id,
                operator_note=excluded.operator_note,
                updated_at=excluded.updated_at
            """,
            [
                (
                    store.store_id,
                    store.store_name,
                    store.browser_profile,
                    store.template_store_name,
                    store.warehouse_target,
                    store.mockup_pack_id,
                    store.operator_note,
                    now,
                )
                for store in stores
            ],
        )
        self.connection.commit()

    def replace_competitors(self, competitors: list[CompetitorRecord]) -> None:
        now = self._utc_now_iso()
        cursor = self.connection.cursor()
        cursor.execute("delete from competitors")
        cursor.executemany(
            """
            insert into competitors (market, category, product_url, holiday_tag, manual_score, remark, updated_at)
            values (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    competitor.market,
                    competitor.category,
                    competitor.product_url,
                    competitor.holiday_tag,
                    competitor.manual_score,
                    competitor.remark,
                    now,
                )
                for competitor in competitors
            ],
        )
        self.connection.commit()

    def get_task(self, task_id: str) -> TaskRecord:
        row = self.connection.execute("select * from tasks where task_id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(f"Task not found: {task_id}")
        return TaskRecord(
            task_id=row["task_id"],
            store_id=row["store_id"],
            market=row["market"],
            category_template=row["category_template"],
            seed_input=row["seed_input"],
            keyword_count=row["keyword_count"],
            images_per_keyword=row["images_per_keyword"],
            layout=row["layout"],
            holiday_tag=row["holiday_tag"] or "",
            publish_deadline=datetime.fromisoformat(row["publish_deadline"]).date() if row["publish_deadline"] else None,
            image_mode=row["image_mode"],
            notes=row["notes"] or "",
        )

    def get_store(self, store_id: str) -> StoreRecord:
        row = self.connection.execute("select * from stores where store_id = ?", (store_id,)).fetchone()
        if row is None:
            raise KeyError(f"Store not found: {store_id}")
        return StoreRecord(
            store_id=row["store_id"],
            store_name=row["store_name"],
            browser_profile=row["browser_profile"] or "",
            template_store_name=row["template_store_name"] or "",
            warehouse_target=row["warehouse_target"] or "",
            mockup_pack_id=row["mockup_pack_id"] or "",
            operator_note=row["operator_note"] or "",
        )

    def list_stores(self) -> list[StoreRecord]:
        rows = self.connection.execute(
            """
            select store_id, store_name, browser_profile, template_store_name, warehouse_target, mockup_pack_id, operator_note
            from stores
            order by updated_at desc, store_name asc
            """
        ).fetchall()
        return [
            StoreRecord(
                store_id=row["store_id"],
                store_name=row["store_name"],
                browser_profile=row["browser_profile"] or "",
                template_store_name=row["template_store_name"] or "",
                warehouse_target=row["warehouse_target"] or "",
                mockup_pack_id=row["mockup_pack_id"] or "",
                operator_note=row["operator_note"] or "",
            )
            for row in rows
        ]

    def save_task(self, task: TaskRecord) -> None:
        self.upsert_tasks([task])

    def save_store(self, store: StoreRecord) -> None:
        self.upsert_stores([store])

    def list_product_categories(self, query: str = "", status: str = "active") -> list[ProductCategoryRecord]:
        normalized_query = query.strip().lower()
        normalized_status = status if status in {"active", "inactive", "all"} else "active"
        like_query = f"%{normalized_query}%"
        rows = self.connection.execute(
            """
            select
                c.category_id,
                c.category_code,
                c.category_name,
                c.status,
                c.notes,
                c.updated_at,
                count(s.spec_id) as spec_count
            from product_categories c
            left join category_specs s on s.category_id = c.category_id
            where (? = 'all' or c.status = ?)
              and (
                ? = ''
                or lower(c.category_code) like ?
                or lower(c.category_name) like ?
              )
            group by c.category_id, c.category_code, c.category_name, c.status, c.notes, c.updated_at
            order by
                case c.status when 'active' then 0 else 1 end,
                c.updated_at desc,
                c.category_code asc
            """,
            (normalized_status, normalized_status, normalized_query, like_query, like_query),
        ).fetchall()
        return [
            ProductCategoryRecord(
                category_id=row["category_id"],
                category_code=row["category_code"],
                category_name=row["category_name"],
                status=row["status"],
                notes=row["notes"] or "",
                updated_at=datetime.fromisoformat(row["updated_at"]),
                spec_count=row["spec_count"] or 0,
            )
            for row in rows
        ]

    def get_product_category(self, category_id: str) -> ProductCategoryRecord:
        row = self.connection.execute(
            """
            select
                c.category_id,
                c.category_code,
                c.category_name,
                c.status,
                c.notes,
                c.updated_at,
                count(s.spec_id) as spec_count
            from product_categories c
            left join category_specs s on s.category_id = c.category_id
            where c.category_id = ?
            group by c.category_id, c.category_code, c.category_name, c.status, c.notes, c.updated_at
            """,
            (category_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Category not found: {category_id}")
        return ProductCategoryRecord(
            category_id=row["category_id"],
            category_code=row["category_code"],
            category_name=row["category_name"],
            status=row["status"],
            notes=row["notes"] or "",
            updated_at=datetime.fromisoformat(row["updated_at"]),
            spec_count=row["spec_count"] or 0,
        )

    def save_product_category(self, category: ProductCategoryRecord) -> None:
        now = self._utc_now_iso()
        try:
            self.connection.execute(
                """
                insert into product_categories (
                    category_id, category_code, category_name, status, notes, updated_at
                ) values (?, ?, ?, ?, ?, ?)
                on conflict(category_id) do update set
                    category_code=excluded.category_code,
                    category_name=excluded.category_name,
                    status=excluded.status,
                    notes=excluded.notes,
                    updated_at=excluded.updated_at
                """,
                (
                    category.category_id,
                    category.category_code,
                    category.category_name,
                    category.status,
                    category.notes,
                    now,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateCategoryCodeError(category.category_code) from exc
        self.connection.commit()

    def update_product_category_status(self, category_id: str, status: str) -> None:
        now = self._utc_now_iso()
        cursor = self.connection.execute(
            "update product_categories set status = ?, updated_at = ? where category_id = ?",
            (status, now, category_id),
        )
        if cursor.rowcount == 0:
            raise KeyError(f"Category not found: {category_id}")
        self.connection.commit()

    def get_product_category_stats(self) -> dict[str, int]:
        category_row = self.connection.execute(
            """
            select
                count(*) as total_categories,
                sum(case when status = 'active' then 1 else 0 end) as active_categories,
                sum(case when status = 'inactive' then 1 else 0 end) as inactive_categories
            from product_categories
            """
        ).fetchone()
        spec_row = self.connection.execute("select count(*) as total_specs from category_specs").fetchone()
        return {
            "total_categories": int(category_row["total_categories"] or 0),
            "active_categories": int(category_row["active_categories"] or 0),
            "inactive_categories": int(category_row["inactive_categories"] or 0),
            "total_specs": int(spec_row["total_specs"] or 0),
        }

    def list_category_specs(self, category_id: str) -> list[CategorySpecRecord]:
        rows = self.connection.execute(
            """
            select
                spec_id,
                category_id,
                size_label,
                declared_price_usd,
                reviewed_price_usd,
                accepted_price_usd,
                review_floor_price_usd,
                cost_price_usd,
                length_cm,
                width_cm,
                height_cm,
                weight_kg,
                updated_at
            from category_specs
            where category_id = ?
            order by updated_at desc, spec_id desc
            """,
            (category_id,),
        ).fetchall()
        return [
            CategorySpecRecord(
                spec_id=row["spec_id"],
                category_id=row["category_id"],
                size_label=row["size_label"],
                declared_price_usd=row["declared_price_usd"],
                reviewed_price_usd=row["reviewed_price_usd"],
                accepted_price_usd=row["accepted_price_usd"],
                review_floor_price_usd=row["review_floor_price_usd"],
                cost_price_usd=row["cost_price_usd"],
                length_cm=row["length_cm"],
                width_cm=row["width_cm"],
                height_cm=row["height_cm"],
                weight_kg=row["weight_kg"],
                updated_at=datetime.fromisoformat(row["updated_at"]),
            )
            for row in rows
        ]

    def get_category_spec(self, spec_id: str) -> CategorySpecRecord:
        row = self.connection.execute(
            """
            select
                spec_id,
                category_id,
                size_label,
                declared_price_usd,
                reviewed_price_usd,
                accepted_price_usd,
                review_floor_price_usd,
                cost_price_usd,
                length_cm,
                width_cm,
                height_cm,
                weight_kg,
                updated_at
            from category_specs
            where spec_id = ?
            """,
            (spec_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Category spec not found: {spec_id}")
        return CategorySpecRecord(
            spec_id=row["spec_id"],
            category_id=row["category_id"],
            size_label=row["size_label"],
            declared_price_usd=row["declared_price_usd"],
            reviewed_price_usd=row["reviewed_price_usd"],
            accepted_price_usd=row["accepted_price_usd"],
            review_floor_price_usd=row["review_floor_price_usd"],
            cost_price_usd=row["cost_price_usd"],
            length_cm=row["length_cm"],
            width_cm=row["width_cm"],
            height_cm=row["height_cm"],
            weight_kg=row["weight_kg"],
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def save_category_spec(self, spec: CategorySpecRecord) -> None:
        now = self._utc_now_iso()
        self.connection.execute(
            """
            insert into category_specs (
                spec_id, category_id, size_label, declared_price_usd, reviewed_price_usd, accepted_price_usd,
                review_floor_price_usd, cost_price_usd, length_cm, width_cm, height_cm, weight_kg, updated_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(spec_id) do update set
                category_id=excluded.category_id,
                size_label=excluded.size_label,
                declared_price_usd=excluded.declared_price_usd,
                reviewed_price_usd=excluded.reviewed_price_usd,
                accepted_price_usd=excluded.accepted_price_usd,
                review_floor_price_usd=excluded.review_floor_price_usd,
                cost_price_usd=excluded.cost_price_usd,
                length_cm=excluded.length_cm,
                width_cm=excluded.width_cm,
                height_cm=excluded.height_cm,
                weight_kg=excluded.weight_kg,
                updated_at=excluded.updated_at
            """,
            (
                spec.spec_id,
                spec.category_id,
                spec.size_label,
                spec.declared_price_usd,
                spec.reviewed_price_usd,
                spec.accepted_price_usd,
                spec.review_floor_price_usd,
                spec.cost_price_usd,
                spec.length_cm,
                spec.width_cm,
                spec.height_cm,
                spec.weight_kg,
                now,
            ),
        )
        self.connection.execute(
            "update product_categories set updated_at = ? where category_id = ?",
            (now, spec.category_id),
        )
        self.connection.commit()

    def delete_category_spec(self, spec_id: str) -> None:
        row = self.connection.execute("select category_id from category_specs where spec_id = ?", (spec_id,)).fetchone()
        self.connection.execute("delete from category_specs where spec_id = ?", (spec_id,))
        if row is not None:
            self.connection.execute(
                "update product_categories set updated_at = ? where category_id = ?",
                (self._utc_now_iso(), row["category_id"]),
            )
        self.connection.commit()

    def save_search_term(self, search_term: SearchTermRecord) -> None:
        created_at = search_term.created_at.isoformat() if search_term.created_at else self._utc_now_iso()
        self.connection.execute(
            """
            insert into search_terms (
                search_id, mode, market, category_value, holiday_enabled, holiday_name, requested_count,
                prompt_template, rendered_prompt, image_path, status, error_message, created_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(search_id) do update set
                mode=excluded.mode,
                market=excluded.market,
                category_value=excluded.category_value,
                holiday_enabled=excluded.holiday_enabled,
                holiday_name=excluded.holiday_name,
                requested_count=excluded.requested_count,
                prompt_template=excluded.prompt_template,
                rendered_prompt=excluded.rendered_prompt,
                image_path=excluded.image_path,
                status=excluded.status,
                error_message=excluded.error_message
            """,
            (
                search_term.search_id,
                search_term.mode,
                search_term.market,
                search_term.category_value,
                1 if search_term.holiday_enabled else 0,
                search_term.holiday_name,
                search_term.requested_count,
                search_term.prompt_template,
                search_term.rendered_prompt,
                search_term.image_path,
                search_term.status,
                search_term.error_message,
                created_at,
            ),
        )
        self.connection.commit()

    def replace_search_term_results(self, search_id: str, results: list[SearchTermResultRecord]) -> None:
        cursor = self.connection.cursor()
        cursor.execute("delete from search_term_results where search_id = ?", (search_id,))
        cursor.executemany(
            """
            insert into search_term_results (
                result_id, search_id, rank, english_keyword, chinese_explanation, subject_tag, style_tag
            ) values (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    item.result_id,
                    item.search_id,
                    item.rank,
                    item.english_keyword,
                    item.chinese_explanation,
                    item.subject_tag,
                    item.style_tag,
                )
                for item in results
            ],
        )
        self.connection.commit()

    def get_search_term(self, search_id: str) -> SearchTermRecord:
        row = self.connection.execute(
            """
            select
                s.search_id,
                s.mode,
                s.market,
                s.category_value,
                s.holiday_enabled,
                s.holiday_name,
                s.requested_count,
                s.prompt_template,
                s.rendered_prompt,
                s.image_path,
                s.status,
                s.error_message,
                s.created_at,
                count(r.result_id) as result_count
            from search_terms s
            left join search_term_results r on r.search_id = s.search_id
            where s.search_id = ?
            group by
                s.search_id, s.mode, s.market, s.category_value, s.holiday_enabled, s.holiday_name,
                s.requested_count, s.prompt_template, s.rendered_prompt, s.image_path, s.status, s.error_message, s.created_at
            """,
            (search_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Search term record not found: {search_id}")
        return SearchTermRecord(
            search_id=row["search_id"],
            mode=row["mode"],
            market=row["market"],
            category_value=row["category_value"],
            holiday_enabled=bool(row["holiday_enabled"]),
            holiday_name=row["holiday_name"] or "",
            requested_count=row["requested_count"],
            prompt_template=row["prompt_template"],
            rendered_prompt=row["rendered_prompt"],
            image_path=row["image_path"] or "",
            status=row["status"],
            error_message=row["error_message"] or "",
            created_at=datetime.fromisoformat(row["created_at"]),
            result_count=row["result_count"] or 0,
        )

    def list_search_terms(self, limit: int | None = None) -> list[SearchTermRecord]:
        limit_sql = "limit ?" if limit is not None else ""
        params: tuple[object, ...] = (limit,) if limit is not None else ()
        rows = self.connection.execute(
            f"""
            select
                s.search_id,
                s.mode,
                s.market,
                s.category_value,
                s.holiday_enabled,
                s.holiday_name,
                s.requested_count,
                s.prompt_template,
                s.rendered_prompt,
                s.image_path,
                s.status,
                s.error_message,
                s.created_at,
                count(r.result_id) as result_count
            from search_terms s
            left join search_term_results r on r.search_id = s.search_id
            group by
                s.search_id, s.mode, s.market, s.category_value, s.holiday_enabled, s.holiday_name,
                s.requested_count, s.prompt_template, s.rendered_prompt, s.image_path, s.status, s.error_message, s.created_at
            order by s.created_at desc, s.search_id desc
            {limit_sql}
            """,
            params,
        ).fetchall()
        return [
            SearchTermRecord(
                search_id=row["search_id"],
                mode=row["mode"],
                market=row["market"],
                category_value=row["category_value"],
                holiday_enabled=bool(row["holiday_enabled"]),
                holiday_name=row["holiday_name"] or "",
                requested_count=row["requested_count"],
                prompt_template=row["prompt_template"],
                rendered_prompt=row["rendered_prompt"],
                image_path=row["image_path"] or "",
                status=row["status"],
                error_message=row["error_message"] or "",
                created_at=datetime.fromisoformat(row["created_at"]),
                result_count=row["result_count"] or 0,
            )
            for row in rows
        ]

    def get_search_term_results(self, search_id: str) -> list[SearchTermResultRecord]:
        rows = self.connection.execute(
            """
            select result_id, search_id, rank, english_keyword, chinese_explanation, subject_tag, style_tag
            from search_term_results
            where search_id = ?
            order by rank asc, result_id asc
            """,
            (search_id,),
        ).fetchall()
        return [
            SearchTermResultRecord(
                result_id=row["result_id"],
                search_id=row["search_id"],
                rank=row["rank"],
                english_keyword=row["english_keyword"],
                chinese_explanation=row["chinese_explanation"],
                subject_tag=row["subject_tag"],
                style_tag=row["style_tag"],
            )
            for row in rows
        ]

    def get_competitors(self, market: str, category: str) -> list[CompetitorRecord]:
        rows = self.connection.execute(
            """
            select market, category, product_url, holiday_tag, manual_score, remark
            from competitors
            where lower(market) = lower(?) and lower(category) = lower(?)
            """,
            (market, category),
        ).fetchall()
        if not rows:
            rows = self.connection.execute(
                """
                select market, category, product_url, holiday_tag, manual_score, remark
                from competitors
                where lower(market) = lower(?)
                """,
                (market,),
            ).fetchall()
        return [
            CompetitorRecord(
                market=row["market"],
                category=row["category"],
                product_url=row["product_url"],
                holiday_tag=row["holiday_tag"] or "",
                manual_score=row["manual_score"],
                remark=row["remark"] or "",
            )
            for row in rows
        ]

    def list_tasks(self) -> list[TaskRunSummary]:
        rows = self.connection.execute(
            """
            select
                t.task_id,
                coalesce(s.status, 'pending') as status,
                coalesce(s.current_stage, 'not_started') as current_stage,
                s.manifest_path,
                coalesce(s.updated_at, t.updated_at) as updated_at
            from tasks t
            left join task_state s on s.task_id = t.task_id
            order by t.task_id
            """
        ).fetchall()
        return [
            TaskRunSummary(
                task_id=row["task_id"],
                status=row["status"],
                current_stage=row["current_stage"],
                manifest_path=Path(row["manifest_path"]) if row["manifest_path"] else None,
                updated_at=datetime.fromisoformat(row["updated_at"]),
            )
            for row in rows
        ]

    def list_recent_tasks(self, limit: int = 6) -> list[TaskRunSummary]:
        return self.list_tasks()[:limit]

    def update_task_state(self, task_id: str, status: str, current_stage: str, manifest_path: Path | None = None) -> None:
        now = self._utc_now_iso()
        self.connection.execute(
            """
            insert into task_state (task_id, status, current_stage, manifest_path, updated_at)
            values (?, ?, ?, ?, ?)
            on conflict(task_id) do update set
                status=excluded.status,
                current_stage=excluded.current_stage,
                manifest_path=excluded.manifest_path,
                updated_at=excluded.updated_at
            """,
            (task_id, status, current_stage, str(manifest_path) if manifest_path else None, now),
        )
        self.connection.commit()

    def log_event(self, task_id: str, stage: str, level: str, message: str, payload: dict | None = None) -> None:
        self.connection.execute(
            """
            insert into task_events (task_id, stage, level, message, payload_json, created_at)
            values (?, ?, ?, ?, ?, ?)
            """,
            (task_id, stage, level, message, json.dumps(payload, ensure_ascii=False) if payload else None, self._utc_now_iso()),
        )
        self.connection.commit()

    def save_keyword_candidates(self, task_id: str, candidates: list[KeywordCandidate]) -> None:
        self.connection.executemany(
            """
            insert into keyword_candidates (task_id, keyword, reason, preview_url, preview_count, approved)
            values (?, ?, ?, ?, ?, ?)
            on conflict(task_id, keyword) do update set
                reason=excluded.reason,
                preview_url=excluded.preview_url,
                preview_count=excluded.preview_count,
                approved=excluded.approved
            """,
            [
                (
                    task_id,
                    candidate.keyword,
                    candidate.reason,
                    candidate.preview_url,
                    candidate.preview_count,
                    1 if candidate.approved else 0,
                )
                for candidate in candidates
            ],
        )
        self.connection.commit()

    def get_keyword_candidates(self, task_id: str) -> list[KeywordCandidate]:
        rows = self.connection.execute(
            "select keyword, reason, preview_url, preview_count, approved from keyword_candidates where task_id = ? order by keyword",
            (task_id,),
        ).fetchall()
        return [
            KeywordCandidate(
                keyword=row["keyword"],
                reason=row["reason"],
                preview_url=row["preview_url"] or "",
                preview_count=row["preview_count"] or 0,
                approved=bool(row["approved"]),
            )
            for row in rows
        ]

    def approve_keywords(self, task_id: str, approved: list[str]) -> None:
        cursor = self.connection.cursor()
        cursor.execute("update keyword_candidates set approved = 0 where task_id = ?", (task_id,))
        cursor.executemany(
            "update keyword_candidates set approved = 1 where task_id = ? and keyword = ?",
            [(task_id, keyword) for keyword in approved],
        )
        self.connection.commit()

    def get_approved_keywords(self, task_id: str) -> list[str]:
        rows = self.connection.execute(
            "select keyword from keyword_candidates where task_id = ? and approved = 1 order by keyword",
            (task_id,),
        ).fetchall()
        return [row["keyword"] for row in rows]

    def get_task_events(self, task_id: str, limit: int = 50) -> list[dict[str, object]]:
        rows = self.connection.execute(
            """
            select stage, level, message, payload_json, created_at
            from task_events
            where task_id = ?
            order by id desc
            limit ?
            """,
            (task_id, limit),
        ).fetchall()
        events: list[dict[str, object]] = []
        for row in rows:
            payload = json.loads(row["payload_json"]) if row["payload_json"] else None
            events.append(
                {
                    "stage": row["stage"],
                    "level": row["level"],
                    "message": row["message"],
                    "payload": payload,
                    "created_at": row["created_at"],
                }
            )
        return events

    def generate_next_store_id(self, prefix: str = "STORE") -> str:
        rows = self.connection.execute("select store_id from stores order by store_id").fetchall()
        pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$", re.IGNORECASE)
        max_id = 0
        for row in rows:
            match = pattern.match(row["store_id"])
            if match:
                max_id = max(max_id, int(match.group(1)))
        return f"{prefix}{max_id + 1:03d}"

    def generate_next_task_id(self, prefix: str = "TASK") -> str:
        today_prefix = f"{prefix}{datetime.now(UTC).strftime('%Y%m%d')}-"
        rows = self.connection.execute(
            "select task_id from tasks where task_id like ? order by task_id",
            (f"{today_prefix}%",),
        ).fetchall()
        pattern = re.compile(rf"^{re.escape(today_prefix)}(\d+)$")
        max_id = 0
        for row in rows:
            match = pattern.match(row["task_id"])
            if match:
                max_id = max(max_id, int(match.group(1)))
        return f"{today_prefix}{max_id + 1:03d}"

    def generate_next_category_id(self, prefix: str = "CAT") -> str:
        rows = self.connection.execute("select category_id from product_categories order by category_id").fetchall()
        pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$", re.IGNORECASE)
        max_id = 0
        for row in rows:
            match = pattern.match(row["category_id"])
            if match:
                max_id = max(max_id, int(match.group(1)))
        return f"{prefix}{max_id + 1:03d}"

    def generate_next_spec_id(self, prefix: str = "SPEC") -> str:
        rows = self.connection.execute("select spec_id from category_specs order by spec_id").fetchall()
        pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$", re.IGNORECASE)
        max_id = 0
        for row in rows:
            match = pattern.match(row["spec_id"])
            if match:
                max_id = max(max_id, int(match.group(1)))
        return f"{prefix}{max_id + 1:03d}"

    def generate_next_search_id(self, prefix: str = "SEARCH") -> str:
        today_prefix = f"{prefix}{datetime.now(UTC).strftime('%Y%m%d')}-"
        rows = self.connection.execute(
            "select search_id from search_terms where search_id like ? order by search_id",
            (f"{today_prefix}%",),
        ).fetchall()
        pattern = re.compile(rf"^{re.escape(today_prefix)}(\d+)$")
        max_id = 0
        for row in rows:
            match = pattern.match(row["search_id"])
            if match:
                max_id = max(max_id, int(match.group(1)))
        return f"{today_prefix}{max_id + 1:03d}"

    def generate_next_search_result_id(self, prefix: str = "SR") -> str:
        rows = self.connection.execute("select result_id from search_term_results order by result_id").fetchall()
        pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$", re.IGNORECASE)
        max_id = 0
        for row in rows:
            match = pattern.match(row["result_id"])
            if match:
                max_id = max(max_id, int(match.group(1)))
        return f"{prefix}{max_id + 1:05d}"
