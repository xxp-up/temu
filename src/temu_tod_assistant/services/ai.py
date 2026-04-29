from __future__ import annotations

import re
from collections import OrderedDict
from pathlib import Path

from ..models import CompetitorRecord, KeywordCandidate, TaskRecord
from ..rules import CategoryRule, MarketRule

STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "this",
    "that",
    "your",
    "image",
    "pattern",
    "design",
    "style",
    "photo",
    "picture",
}

HOLIDAY_HINTS = {
    "christmas": ["christmas", "snowflake", "gift", "holiday"],
    "halloween": ["pumpkin", "spooky", "ghost", "autumn"],
    "valentine": ["rose", "heart", "romantic", "pink"],
    "easter": ["bunny", "egg", "pastel", "spring"],
    "mother": ["floral", "gift", "soft", "elegant"],
    "thanksgiving": ["harvest", "autumn", "pumpkin", "turkey"],
    "independence": ["stars", "stripes", "patriotic", "flag"],
}


class HeuristicAIProvider:
    def __init__(self, provider_name: str = "heuristic") -> None:
        self.provider_name = provider_name

    def generate_keyword_candidates(
        self,
        task: TaskRecord,
        category_rule: CategoryRule,
        market_rule: MarketRule,
        competitors: list[CompetitorRecord],
    ) -> list[KeywordCandidate]:
        competitor_terms = self._extract_competitor_terms(competitors)
        seed_terms = self._extract_seed_terms(task.seed_input)
        holiday_terms = self._extract_holiday_terms(task.holiday_tag)
        subjects = seed_terms or competitor_terms or category_rule.sample_subjects
        styles = holiday_terms or category_rule.sample_styles
        candidates: list[KeywordCandidate] = []
        limit = max(task.keyword_count * 2, task.keyword_count + 3)
        for subject in subjects:
            for style in styles:
                if subject == style:
                    continue
                keyword = f"{subject} {style}".strip()
                if len(keyword.split()) > 3:
                    continue
                candidates.append(
                    KeywordCandidate(
                        keyword=keyword,
                        reason=f"{category_rule.display_name} x {market_rule.display_name} heuristic pairing",
                    )
                )
                if len(candidates) >= limit:
                    return self._dedupe_candidates(candidates)
        return self._dedupe_candidates(candidates)

    def generate_title_candidates(
        self,
        task: TaskRecord,
        category_rule: CategoryRule,
        market_rule: MarketRule,
        approved_keywords: list[str],
    ) -> list[str]:
        seed_terms = self._extract_seed_terms(task.seed_input)
        keyword_phrase = approved_keywords[0] if approved_keywords else " ".join(seed_terms[:2]) or category_rule.display_name
        subject = keyword_phrase.split()[0]
        style = keyword_phrase.split()[-1]
        pattern = self._humanize(keyword_phrase)
        scene = self._pick_scene(category_rule.key, market_rule.key)
        special_scene = self._pick_special_scene(task.holiday_tag, market_rule.key)
        decor = self._pick_decor(category_rule.key, market_rule.key)
        benefits = self._pick_benefits(category_rule.key)
        holiday = self._format_holiday(task.holiday_tag)
        titles = []
        for template in category_rule.title_templates[:5]:
            filled = template.format(
                pattern=pattern,
                style=style,
                scene=scene,
                special_scene=special_scene,
                decor=decor,
                category=category_rule.display_name,
                holiday=holiday,
                benefits=benefits,
                subject=subject,
            )
            titles.append(self._sanitize_title(filled, category_rule))
        return list(OrderedDict.fromkeys(title.strip(" ,") for title in titles if title.strip(" ,")))

    def generate_image_drafts(
        self,
        task: TaskRecord,
        category_rule: CategoryRule,
        approved_keywords: list[str],
    ) -> list[dict[str, str]]:
        keyword_phrase = approved_keywords[0] if approved_keywords else category_rule.sample_subjects[0]
        holiday = self._format_holiday(task.holiday_tag)
        base_prompt = (
            f"{keyword_phrase}, {category_rule.display_name} printable artwork, "
            f"clean edges, production-ready layout, {holiday}".strip(", ")
        )
        drafts = [
            {
                "mode": "collected_edit",
                "title": "采集图二改流",
                "prompt": (
                    f"Refine collected artwork for {category_rule.display_name}: "
                    f"keep core subject, remove material claims, improve print clarity, "
                    f"retain clean composition, {holiday}"
                ).strip(", "),
            },
            {
                "mode": "ai_generate",
                "title": "AI 纯生成图流",
                "prompt": base_prompt,
            },
        ]
        normalized_mode = task.image_mode.lower()
        if normalized_mode in {"collected_edit", "collect", "采集改图"}:
            return drafts[:1]
        if normalized_mode in {"ai_generate", "ai_only", "纯生图"}:
            return drafts[1:]
        return drafts

    def _extract_seed_terms(self, seed_input: str) -> list[str]:
        name = Path(seed_input).stem if "\\" in seed_input or "/" in seed_input else seed_input
        ascii_terms = re.findall(r"[a-zA-Z]{3,}", name.lower())
        filtered = [term for term in ascii_terms if term not in STOPWORDS]
        return list(OrderedDict.fromkeys(filtered))[:6]

    def _extract_competitor_terms(self, competitors: list[CompetitorRecord]) -> list[str]:
        terms: list[str] = []
        for competitor in competitors[:10]:
            terms.extend(re.findall(r"[a-zA-Z]{3,}", competitor.remark.lower()))
            terms.extend(re.findall(r"[a-zA-Z]{3,}", competitor.product_url.lower()))
        filtered = [term for term in terms if term not in STOPWORDS]
        return list(OrderedDict.fromkeys(filtered))[:6]

    def _extract_holiday_terms(self, holiday_tag: str) -> list[str]:
        normalized = holiday_tag.lower()
        for key, values in HOLIDAY_HINTS.items():
            if key in normalized:
                return values
        return []

    def _dedupe_candidates(self, candidates: list[KeywordCandidate]) -> list[KeywordCandidate]:
        unique: OrderedDict[str, KeywordCandidate] = OrderedDict()
        for candidate in candidates:
            normalized = candidate.keyword.strip().lower()
            if normalized and normalized not in unique:
                unique[normalized] = candidate
        return list(unique.values())

    def _pick_scene(self, category_key: str, market_key: str) -> str:
        mapping = {
            "scarf": "daily wear and outdoor styling",
            "tapestry": "bedroom, dorm, and living room decor",
            "tablecloth": "dining room, kitchen, and party setup",
            "stair_runner": "hallway, staircase, and farmhouse home",
            "cosmetic_bag": "travel, vanity, and daily storage",
            "bath_wrap_set": "home bath, spa day, and self-care routine",
            "diatom_mat": "bathroom, entryway, and sink area",
        }
        scene = mapping.get(category_key, "daily home use")
        if market_key == "eu":
            return scene.replace("party setup", "host table styling")
        return scene

    def _pick_special_scene(self, holiday_tag: str, market_key: str) -> str:
        if holiday_tag:
            return f"{holiday_tag} gifting and seasonal display"
        if market_key == "eu":
            return "minimal home refresh and guest-ready styling"
        return "gift-ready use and seasonal refresh"

    def _pick_decor(self, category_key: str, market_key: str) -> str:
        base = {
            "scarf": "fashion accent",
            "tapestry": "room decor",
            "tablecloth": "table styling",
            "stair_runner": "home decor",
            "cosmetic_bag": "portable organizer",
            "bath_wrap_set": "bath accessory",
            "diatom_mat": "floor accent",
        }
        value = base.get(category_key, "home accessory")
        if market_key == "eu":
            return f"clean-line {value}"
        return value

    def _pick_benefits(self, category_key: str) -> str:
        mapping = {
            "cosmetic_bag": "large capacity, easy carry, tidy storage",
            "bath_wrap_set": "quick use, simple storage, gift-ready",
            "scarf": "multi-use styling, travel friendly, everyday wear",
        }
        return mapping.get(category_key, "daily use, gift-ready, easy styling")

    def _sanitize_title(self, text: str, category_rule: CategoryRule) -> str:
        sanitized = re.sub(r"\s+", " ", text).strip()
        for word in category_rule.title_remove_words + category_rule.banned_materials + category_rule.banned_features:
            sanitized = re.sub(rf"\b{re.escape(word)}\b", "", sanitized, flags=re.IGNORECASE)
        sanitized = re.sub(r"\s+,", ",", sanitized)
        sanitized = re.sub(r",\s*,", ", ", sanitized)
        sanitized = re.sub(r"\s{2,}", " ", sanitized)
        return sanitized.strip(" ,")

    def _humanize(self, text: str) -> str:
        return text.replace("_", " ").replace("-", " ").strip()

    def _format_holiday(self, holiday_tag: str) -> str:
        return holiday_tag.strip() if holiday_tag.strip() else "gift-ready"
