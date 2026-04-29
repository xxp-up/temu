from __future__ import annotations

from datetime import date, datetime

from ..models import TaskRecord
from ..rules import CategoryRule, MarketRule


class SeasonalPlanner:
    def build_market_plan(
        self,
        market_rule: MarketRule,
        category_rule: CategoryRule,
        reference_date: date | None = None,
        default_windows: tuple[int, int, int] = (45, 30, 14),
    ) -> list[dict[str, object]]:
        today = reference_date or date.today()
        plan: list[dict[str, object]] = []
        for holiday in market_rule.holiday_windows:
            holiday_date = date(today.year, *map(int, holiday.month_day.split("-")))
            if holiday_date < today:
                holiday_date = date(today.year + 1, *map(int, holiday.month_day.split("-")))
            days_left = (holiday_date - today).days
            if days_left > 180:
                continue
            recommended_windows = sorted(set(default_windows + (holiday.lead_days,)), reverse=True)
            active_windows = [window for window in recommended_windows if days_left >= window]
            if not active_windows:
                active_windows = [min(recommended_windows)]
            plan.append(
                {
                    "holiday": holiday.name,
                    "holiday_date": holiday_date.isoformat(),
                    "days_left": days_left,
                    "active_windows": active_windows,
                    "category": category_rule.display_name,
                    "suggested_tags": holiday.suggested_tags[:4],
                    "style_notes": market_rule.style_notes[:2],
                }
            )
        return plan

    def build_task_plan(
        self,
        task: TaskRecord,
        market_rule: MarketRule,
        category_rule: CategoryRule,
        reference_date: date | None = None,
    ) -> dict[str, object]:
        today = reference_date or date.today()
        due_days = (task.publish_deadline - today).days if task.publish_deadline else None
        market_plan = self.build_market_plan(market_rule, category_rule, today)
        return {
            "task_id": task.task_id,
            "market": market_rule.display_name,
            "category": category_rule.display_name,
            "publish_deadline": task.publish_deadline.isoformat() if task.publish_deadline else "",
            "days_to_deadline": due_days,
            "upcoming_windows": market_plan[:5],
        }
