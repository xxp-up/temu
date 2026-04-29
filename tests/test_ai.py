import base64
from datetime import date
from pathlib import Path

import pytest

from temu_tod_assistant.config import AppConfig
from temu_tod_assistant.models import TaskRecord
from temu_tod_assistant.services.ai import HeuristicAIProvider
from temu_tod_assistant.services.siliconflow import SiliconFlowError, SiliconFlowModelService
from temu_tod_assistant.services.search_terms import SearchTermAIError, SearchTermAIService


def test_title_generation_strips_banned_words(bundled_rules):
    provider = HeuristicAIProvider()
    task = TaskRecord(
        task_id="TASK001",
        store_id="STORE001",
        market="us",
        category_template="楼梯垫",
        seed_input="boho floral pvc personalized design",
        keyword_count=3,
        images_per_keyword=2,
        layout="Square",
        holiday_tag="Halloween",
        publish_deadline=date(2026, 10, 1),
        image_mode="both",
        notes="",
    )
    rule = bundled_rules.resolve_category("楼梯垫")
    market = bundled_rules.resolve_market("us")
    titles = provider.generate_title_candidates(task, rule, market, ["boho floral"])
    assert titles
    joined = " ".join(titles).lower()
    assert "pvc" not in joined
    assert "personalized" not in joined


def test_search_term_service_filters_invalid_results():
    config = AppConfig(
        chrome_profile_path=Path("profiles/chrome"),
        edge_profile_path=Path("profiles/edge"),
        download_root=Path("downloads"),
        ai_base_url="https://example.com/v1",
        ai_model="text-model",
        ai_api_key="token",
    )
    service = SearchTermAIService(config)

    service._request_completion = lambda **_: {  # type: ignore[method-assign]
        "results": [
            {
                "english_keyword": "boho floral",
                "chinese_explanation": "波西米亚花卉图案",
                "subject_tag": "boho",
                "style_tag": "floral",
            },
            {
                "english_keyword": "too many words",
                "chinese_explanation": "无效结果",
                "subject_tag": "too",
                "style_tag": "many",
            },
            {
                "english_keyword": "ghost art",
                "chinese_explanation": "幽灵艺术风图案",
                "subject_tag": "ghost",
                "style_tag": "art",
            },
        ]
    }

    result = service.generate(mode="category", rendered_prompt="demo", requested_count=3)
    assert [item["english_keyword"] for item in result.results] == ["boho floral", "ghost art"]
    assert "2 条有效结果" in result.warning_message


def test_search_term_service_blocks_image_mode_without_vision_model():
    config = AppConfig(
        chrome_profile_path=Path("profiles/chrome"),
        edge_profile_path=Path("profiles/edge"),
        download_root=Path("downloads"),
        ai_base_url="https://example.com/v1",
        ai_model="text-model",
        ai_vision_model=None,
        ai_api_key="token",
    )
    service = SearchTermAIService(config)

    with pytest.raises(SearchTermAIError):
        service.generate(mode="image", rendered_prompt="demo", requested_count=2, image_path=Path("demo.png"))


def test_search_term_service_uses_configured_timeouts(monkeypatch):
    image_path = Path("tests/.tmp-timeout-image.png")
    image_path.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9oN8BP8AAAAASUVORK5CYII="))
    config = AppConfig(
        chrome_profile_path=Path("profiles/chrome"),
        edge_profile_path=Path("profiles/edge"),
        download_root=Path("downloads"),
        ai_base_url="https://example.com/v1",
        ai_model="text-model",
        ai_vision_model="vision-model",
        ai_api_key="token",
        ai_request_timeout_seconds=12,
        ai_vision_timeout_seconds=34,
    )
    service = SearchTermAIService(config)
    captured: list[int] = []

    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "{\"results\": []}"}}]}

    class DummyClient:
        def __init__(self, timeout):
            captured.append(timeout)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, *args, **kwargs):
            return DummyResponse()

    monkeypatch.setattr("temu_tod_assistant.services.search_terms.httpx.Client", DummyClient)

    try:
        with pytest.raises(SearchTermAIError):
            service.generate(mode="category", rendered_prompt="demo", requested_count=1)
        with pytest.raises(SearchTermAIError):
            service.generate(mode="image", rendered_prompt="demo", requested_count=1, image_path=image_path)
    finally:
        if image_path.exists():
            image_path.unlink()

    assert captured == [12, 34]


def test_siliconflow_model_service_parses_models(monkeypatch):
    service = SiliconFlowModelService()

    class DummyResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "data": [
                    {"id": "Qwen/Qwen3-VL-32B-Instruct", "owned_by": "Qwen"},
                    {"id": "Qwen/Qwen2.5-7B-Instruct", "owned_by": "Qwen"},
                ]
            }

    class DummyClient:
        def __init__(self, timeout):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, *args, **kwargs):
            return DummyResponse()

    monkeypatch.setattr("temu_tod_assistant.services.siliconflow.httpx.Client", DummyClient)
    models = service.list_models(base_url="https://api.siliconflow.com/v1", api_key="token")
    assert [item.id for item in models] == ["Qwen/Qwen2.5-7B-Instruct", "Qwen/Qwen3-VL-32B-Instruct"]


def test_siliconflow_model_service_surfaces_clear_401(monkeypatch):
    service = SiliconFlowModelService()

    class DummyResponse:
        status_code = 401

        def raise_for_status(self):
            raise httpx.HTTPStatusError("401", request=None, response=self)

        def json(self):
            return {}

    class DummyClient:
        def __init__(self, timeout):
            self.timeout = timeout

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def get(self, *args, **kwargs):
            return DummyResponse()

    import httpx

    monkeypatch.setattr("temu_tod_assistant.services.siliconflow.httpx.Client", DummyClient)
    with pytest.raises(SiliconFlowError, match="当前 API Key 无效、已失效，或与当前 API 域名不匹配"):
        service.list_models(base_url="https://api.siliconflow.com/v1", api_key="bad-token")
