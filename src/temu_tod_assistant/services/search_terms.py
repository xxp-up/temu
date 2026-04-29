from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..config import AppConfig
from ..rules import MarketRule

DEFAULT_SEARCH_TERM_PROMPT_TEMPLATE = """我是做电商跨境的，做的类目是{商品类目}，我们是做POD形式的。
{节日要求}
帮我找一下 Temu 上卖得比较好的相关搜索关键词，写 {返回结果条数} 条关于图案的搜索提示词。
要求中文解释，关键词英文。
按照 Midjourney Explore 的搜索算法高命中公式来写。
主体、风格标签能搜索出来的搜索词，一定要精准短小，每条严格 2 个英文词，高命中。"""

_KEYWORD_PATTERN = re.compile(r"^[A-Za-z]+(?:[-'][A-Za-z]+)?\s+[A-Za-z]+(?:[-'][A-Za-z]+)?$")


@dataclass(slots=True)
class SearchTermGenerationResult:
    results: list[dict[str, str]]
    warning_message: str = ""


class SearchTermAIError(RuntimeError):
    """Raised when search-term generation cannot complete successfully."""


class SearchTermAIService:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def render_prompt(
        self,
        prompt_template: str,
        market_rule: MarketRule,
        category_value: str,
        requested_count: int,
        holiday_name: str = "",
    ) -> str:
        holiday_block = f"节日限定：{holiday_name}。" if holiday_name else ""
        rendered = (
            prompt_template.replace("{商品类目}", category_value.strip())
            .replace("{节假日}", holiday_name.strip())
            .replace("{返回结果条数}", str(requested_count))
            .replace("{市场站点}", market_rule.display_name)
            .replace("{节日要求}", holiday_block)
        )
        lines = [line.rstrip() for line in rendered.splitlines()]
        compact_lines = [line for line in lines if line.strip()]
        compact_lines.append(f"当前市场：{market_rule.display_name}。")
        if market_rule.style_notes:
            compact_lines.append(f"市场风格参考：{'；'.join(market_rule.style_notes[:2])}")
        compact_lines.append("只返回 JSON，格式为 {\"results\": [{\"english_keyword\": \"\", \"chinese_explanation\": \"\", \"subject_tag\": \"\", \"style_tag\": \"\"}]}。")
        return "\n".join(compact_lines).strip()

    def generate(
        self,
        *,
        mode: str,
        rendered_prompt: str,
        requested_count: int,
        image_path: Path | None = None,
    ) -> SearchTermGenerationResult:
        self._resolve_model(mode, image_path)
        raw_payload = self._request_completion(mode=mode, rendered_prompt=rendered_prompt, image_path=image_path)
        raw_results = self._extract_results(raw_payload)
        valid_results = self._validate_results(raw_results)
        if not valid_results:
            raise SearchTermAIError("AI 未返回可用的两词英文关键词结果。")
        warning_message = ""
        if len(valid_results) < requested_count:
            warning_message = f"AI 仅返回 {len(valid_results)} 条有效结果，少于请求的 {requested_count} 条。"
        return SearchTermGenerationResult(results=valid_results[:requested_count], warning_message=warning_message)

    def _request_completion(self, *, mode: str, rendered_prompt: str, image_path: Path | None) -> object:
        api_key = self._resolve_api_key()
        base_url = (self.config.ai_base_url or "").strip()
        if not base_url:
            raise SearchTermAIError("未配置 AI Base URL，请先到设置页补充。")
        model = self._resolve_model(mode, image_path)
        payload = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You generate high-precision ecommerce search terms for Midjourney Explore. "
                        "Return valid JSON only. Every english_keyword must contain exactly two English words. "
                        "Each result must include english_keyword, chinese_explanation, subject_tag, style_tag."
                    ),
                },
                {
                    "role": "user",
                    "content": self._build_user_content(rendered_prompt, image_path),
                },
            ],
        }
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        endpoint = f"{base_url.rstrip('/')}/chat/completions"
        timeout_seconds = self.config.ai_vision_timeout_seconds if (mode == "image" or image_path is not None) else self.config.ai_request_timeout_seconds
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                response = client.post(endpoint, headers=headers, json=payload)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            message = self._extract_http_error_message(exc.response)
            raise SearchTermAIError(message) from exc
        except httpx.HTTPError as exc:
            raise SearchTermAIError(f"AI 请求失败：{exc}") from exc

        data = response.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise SearchTermAIError("AI 返回格式无法识别。") from exc
        return self._parse_message_content(content)

    def _resolve_api_key(self) -> str:
        token = (self.config.ai_api_key or "").strip() or os.getenv("OPENAI_API_KEY", "").strip() or os.getenv("AI_API_KEY", "").strip()
        if not token:
            raise SearchTermAIError("未配置 AI API Key，请先到设置页补充，或设置 OPENAI_API_KEY 环境变量。")
        return token

    def _resolve_model(self, mode: str, image_path: Path | None) -> str:
        if mode == "image" or image_path is not None:
            vision_model = (self.config.ai_vision_model or "").strip()
            if not vision_model:
                raise SearchTermAIError("图片模式需要支持视觉输入的 AI 模型，请先在设置页配置视觉模型。")
            return vision_model
        model = (self.config.ai_model or "").strip()
        if not model:
            raise SearchTermAIError("未配置 AI 文本模型，请先到设置页补充。")
        return model

    def _build_user_content(self, rendered_prompt: str, image_path: Path | None) -> str | list[dict[str, object]]:
        if image_path is None:
            return rendered_prompt
        return [
            {"type": "text", "text": rendered_prompt},
            {"type": "image_url", "image_url": {"url": self._image_path_to_data_url(image_path)}},
        ]

    def _image_path_to_data_url(self, image_path: Path) -> str:
        mime_type = mimetypes.guess_type(image_path.name)[0] or "image/png"
        data = base64.b64encode(image_path.read_bytes()).decode("ascii")
        return f"data:{mime_type};base64,{data}"

    def _parse_message_content(self, content: object) -> object:
        if isinstance(content, str):
            try:
                return json.loads(content)
            except json.JSONDecodeError as exc:
                raise SearchTermAIError("AI 未返回合法 JSON。") from exc
        if isinstance(content, list):
            text_fragments: list[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    text_fragments.append(str(item.get("text") or ""))
            merged = "".join(text_fragments).strip()
            if not merged:
                raise SearchTermAIError("AI 未返回可解析的文本内容。")
            try:
                return json.loads(merged)
            except json.JSONDecodeError as exc:
                raise SearchTermAIError("AI 未返回合法 JSON。") from exc
        if isinstance(content, dict):
            return content
        raise SearchTermAIError("AI 返回内容为空或格式不支持。")

    def _extract_results(self, payload: object) -> list[object]:
        if isinstance(payload, dict) and isinstance(payload.get("results"), list):
            return list(payload["results"])
        raise SearchTermAIError("AI 返回 JSON 中缺少 results 数组。")

    def _validate_results(self, results: list[object]) -> list[dict[str, str]]:
        valid_results: list[dict[str, str]] = []
        seen_keywords: set[str] = set()
        for item in results:
            if not isinstance(item, dict):
                continue
            english_keyword = re.sub(r"\s+", " ", str(item.get("english_keyword") or "")).strip()
            chinese_explanation = str(item.get("chinese_explanation") or "").strip()
            subject_tag = str(item.get("subject_tag") or "").strip()
            style_tag = str(item.get("style_tag") or "").strip()
            normalized = english_keyword.lower()
            if not all([english_keyword, chinese_explanation, subject_tag, style_tag]):
                continue
            if not _KEYWORD_PATTERN.fullmatch(english_keyword):
                continue
            if normalized in seen_keywords:
                continue
            seen_keywords.add(normalized)
            valid_results.append(
                {
                    "english_keyword": english_keyword,
                    "chinese_explanation": chinese_explanation,
                    "subject_tag": subject_tag,
                    "style_tag": style_tag,
                }
            )
        return valid_results

    def _extract_http_error_message(self, response: httpx.Response) -> str:
        if response.status_code == 401 and "siliconflow" in str(self.config.ai_base_url or "").lower():
            return "状态码 401：当前 API Key 无效、已失效，或与当前 API 域名不匹配。若 key 来自 cloud.siliconflow.cn，请优先使用 https://api.siliconflow.cn/v1 。"
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict) and error.get("message"):
                return str(error["message"])
            if isinstance(error, str) and error:
                return error
        return f"AI 请求失败，状态码 {response.status_code}。"
