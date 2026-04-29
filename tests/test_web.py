from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from temu_tod_assistant.cli import _bootstrap_workspace, app
from temu_tod_assistant.config import dump_config, load_config
from temu_tod_assistant.db import SQLiteRepository
from temu_tod_assistant.models import StoreRecord
from temu_tod_assistant.services.siliconflow import SiliconFlowModelService, SiliconFlowTestResult
from temu_tod_assistant.services.search_terms import SearchTermAIService
from temu_tod_assistant.web.app import create_app


def test_ui_command_is_registered():
    runner = CliRunner()
    result = runner.invoke(app, ["ui", "--help"])
    assert result.exit_code == 0
    assert "--open-browser" in result.stdout


def test_web_console_task_flow(tmp_path: Path):
    _bootstrap_workspace(tmp_path)
    repo = SQLiteRepository(tmp_path / ".temu_tod.db")
    repo.save_store(
        StoreRecord(
            store_id="STORE001",
            store_name="美区方巾店",
            browser_profile="chrome-profile",
            template_store_name="template-scarf",
            warehouse_target="义乌",
            mockup_pack_id="mockup-001",
            operator_note="",
        )
    )
    repo.close()

    with TestClient(create_app(tmp_path / "config.yaml")) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "TOD Console" in home.text

        task_page = client.get("/tasks/new")
        assert task_page.status_code == 200
        assert "4 步任务向导" in task_page.text

        preview = client.post(
            "/api/tasks/preview",
            data={
                "store_id": "STORE001",
                "market": "us",
                "category_template": "scarf",
                "holiday_tag": "Christmas",
                "seed_mode": "guided_selection",
                "subject_tags": ["floral"],
                "style_tags": ["western"],
                "keyword_count": "3",
                "images_per_keyword": "2",
                "layout": "Square",
                "image_mode": "both",
            },
        )
        assert preview.status_code == 200
        assert "建议配置" in preview.text

        create = client.post(
            "/api/tasks",
            data={
                "store_id": "STORE001",
                "market": "us",
                "category_template": "scarf",
                "holiday_tag": "Christmas",
                "seed_mode": "guided_selection",
                "subject_tags": ["floral"],
                "style_tags": ["western"],
                "keyword_count": "3",
                "images_per_keyword": "2",
                "layout": "Square",
                "image_mode": "both",
                "intent": "save",
            },
            follow_redirects=False,
        )
        assert create.status_code == 303
        location = create.headers["location"]
        assert location.startswith("/tasks/TASK")

        detail = client.get(location)
        assert detail.status_code == 200
        assert "任务详情" in detail.text

        task_id = location.rsplit("/", 1)[-1]
        run = client.post(f"/api/tasks/{task_id}/run", follow_redirects=False)
        assert run.status_code == 303
        final_detail = client.get(run.headers["location"])
        assert final_detail.status_code == 200
        assert "publish_pack 摘要" in final_detail.text

    manifest_path = tmp_path / "output" / task_id / "manifest.json"
    assert manifest_path.exists()


def test_product_category_management_flow(tmp_path: Path):
    _bootstrap_workspace(tmp_path)
    with TestClient(create_app(tmp_path / "config.yaml")) as client:
        list_page = client.get("/master-data/categories")
        assert list_page.status_code == 200
        assert "商品类目" in list_page.text

        create = client.post(
            "/api/master-data/categories",
            data={
                "category_code": "scarf",
                "category_name": "方巾基础档",
                "status": "active",
                "notes": "优先复用现有 rule key",
            },
            follow_redirects=False,
        )
        assert create.status_code == 303
        category_location = create.headers["location"]
        assert category_location.startswith("/master-data/categories/CAT")

        detail = client.get(category_location)
        assert detail.status_code == 200
        assert "方巾基础档" in detail.text

        category_id = category_location.rsplit("/", 1)[-1].split("?", 1)[0]
        save_spec = client.post(
            f"/api/master-data/categories/{category_id}/specs",
            data={
                "size_label": "90x90cm",
                "declared_price_usd": "12.50",
                "reviewed_price_usd": "11.40",
                "accepted_price_usd": "10.80",
                "review_floor_price_usd": "10.20",
                "cost_price_usd": "6.60",
                "length_cm": "90",
                "width_cm": "90",
                "height_cm": "0.3",
                "weight_kg": "0.18",
            },
            follow_redirects=False,
        )
        assert save_spec.status_code == 303

        detail_after_spec = client.get(f"/master-data/categories/{category_id}")
        assert detail_after_spec.status_code == 200
        assert "90x90cm" in detail_after_spec.text
        assert "12.50" in detail_after_spec.text

        duplicate = client.post(
            "/api/master-data/categories",
            data={
                "category_code": "scarf",
                "category_name": "重复编码类目",
                "status": "active",
                "notes": "",
            },
            follow_redirects=True,
        )
        assert duplicate.status_code == 200
        assert "类目编码已存在" in duplicate.text

        invalid_spec = client.post(
            f"/api/master-data/categories/{category_id}/specs",
            data={
                "size_label": "bad",
                "declared_price_usd": "-1",
                "reviewed_price_usd": "1",
                "accepted_price_usd": "1",
                "review_floor_price_usd": "1",
                "cost_price_usd": "1",
                "length_cm": "1",
                "width_cm": "1",
                "height_cm": "1",
                "weight_kg": "1",
            },
            follow_redirects=True,
        )
        assert invalid_spec.status_code == 200
        assert "规格信息校验失败" in invalid_spec.text

        repo = SQLiteRepository(tmp_path / ".temu_tod.db")
        specs = repo.list_category_specs(category_id)
        assert len(specs) == 1
        spec_id = specs[0].spec_id
        repo.close()

        delete_spec = client.post(
            f"/api/master-data/categories/{category_id}/specs/{spec_id}/delete",
            follow_redirects=False,
        )
        assert delete_spec.status_code == 303

        detail_after_delete = client.get(f"/master-data/categories/{category_id}")
        assert detail_after_delete.status_code == 200
        assert "当前还没有规格记录" in detail_after_delete.text

        repo = SQLiteRepository(tmp_path / ".temu_tod.db")
        assert repo.list_category_specs(category_id) == []
        repo.close()

        deactivate = client.post(
            f"/api/master-data/categories/{category_id}/status",
            data={"status": "inactive"},
            follow_redirects=False,
        )
        assert deactivate.status_code == 303

        active_list = client.get("/master-data/categories")
        assert "方巾基础档" not in active_list.text

        all_list = client.get("/master-data/categories?status=all")
        assert "方巾基础档" in all_list.text


def test_search_term_management_flow(tmp_path: Path, monkeypatch):
    _bootstrap_workspace(tmp_path)
    config = load_config(tmp_path / "config.yaml")
    config.ai_base_url = "https://example.com/v1"
    config.ai_model = "text-model"
    config.ai_api_key = "token"
    dump_config(config, tmp_path / "config.yaml")

    def fake_completion(self, *, mode, rendered_prompt, image_path):
        assert mode == "category"
        assert "方巾" in rendered_prompt
        assert "Independence Day" in rendered_prompt
        return {
            "results": [
                {
                    "english_keyword": "boho floral",
                    "chinese_explanation": "波西米亚花卉图案",
                    "subject_tag": "boho",
                    "style_tag": "floral",
                },
                {
                    "english_keyword": "ghost art",
                    "chinese_explanation": "幽灵艺术风图案",
                    "subject_tag": "ghost",
                    "style_tag": "art",
                },
                {
                    "english_keyword": "too many words",
                    "chinese_explanation": "无效结果",
                    "subject_tag": "too",
                    "style_tag": "many",
                },
            ]
        }

    monkeypatch.setattr(SearchTermAIService, "_request_completion", fake_completion)

    with TestClient(create_app(tmp_path / "config.yaml")) as client:
        workbench = client.get("/master-data/search-terms")
        assert workbench.status_code == 200
        assert "搜索词管理" in workbench.text
        assert "Independence Day" in workbench.text

        generate = client.post(
            "/api/master-data/search-terms/generate",
            data={
                "mode": "category",
                "market": "us",
                "category_value": "方巾",
                "holiday_enabled": "on",
                "holiday_name": "Independence Day",
                "requested_count": "3",
                "prompt_template": "我是做电商跨境的，做的类目是{商品类目}。{节日要求}写{返回结果条数}条。",
            },
            follow_redirects=False,
        )
        assert generate.status_code == 303
        detail = client.get(generate.headers["location"])
        assert detail.status_code == 200
        assert "boho floral" in detail.text
        assert "ghost art" in detail.text
        assert "仅返回 2 条有效结果" in detail.text
        assert "Independence Day" in detail.text

        workbench_after = client.get("/master-data/search-terms")
        assert "方巾" in workbench_after.text
        assert "2" in workbench_after.text

    repo = SQLiteRepository(tmp_path / ".temu_tod.db")
    history = repo.list_search_terms(limit=5)
    assert history
    assert history[0].status == "completed"
    assert history[0].result_count == 2
    repo.close()


def test_search_term_image_mode_requires_vision_model(tmp_path: Path):
    _bootstrap_workspace(tmp_path)
    config = load_config(tmp_path / "config.yaml")
    config.ai_base_url = "https://example.com/v1"
    config.ai_model = "text-model"
    config.ai_api_key = "token"
    config.ai_vision_model = None
    dump_config(config, tmp_path / "config.yaml")

    with TestClient(create_app(tmp_path / "config.yaml")) as client:
        generate = client.post(
            "/api/master-data/search-terms/generate",
            data={
                "mode": "image",
                "market": "us",
                "manual_category_value": "方巾",
                "requested_count": "2",
                "prompt_template": "我是做电商跨境的，做的类目是{商品类目}。写{返回结果条数}条。",
            },
            files={"product_image": ("sample.png", b"fake image bytes", "image/png")},
            follow_redirects=False,
        )
        assert generate.status_code == 303
        detail = client.get(generate.headers["location"])
        assert detail.status_code == 200
        assert "图片模式需要支持视觉输入的 AI 模型" in detail.text


def test_settings_page_supports_siliconflow_config_actions(tmp_path: Path, monkeypatch):
    _bootstrap_workspace(tmp_path)

    def fake_list_models(self, *, base_url, api_key, timeout_seconds=30):
        assert base_url == "https://api.siliconflow.com/v1"
        assert api_key == "token"
        return [
            type("Model", (), {"id": "Qwen/Qwen2.5-7B-Instruct", "owned_by": "Qwen"})(),
            type("Model", (), {"id": "Qwen/Qwen3-VL-32B-Instruct", "owned_by": "Qwen"})(),
        ]

    def fake_test_models(self, **kwargs):
        return SiliconFlowTestResult(
            text_ok=True,
            text_message="文本模型连接正常。",
            vision_ok=False,
            vision_message="视觉模型测试失败：权限不足。",
        )

    monkeypatch.setattr(SiliconFlowModelService, "list_models", fake_list_models)
    monkeypatch.setattr(SiliconFlowModelService, "test_models", fake_test_models)

    with TestClient(create_app(tmp_path / "config.yaml")) as client:
        settings = client.get("/settings")
        assert settings.status_code == 200
        assert "维护密钥、模型和运行参数" in settings.text
        assert "硅基流动优先的 OpenAI-compatible 设置" in settings.text

        refresh = client.post(
            "/api/settings/ai/models",
            data={
                "ai_base_url": "https://api.siliconflow.com/v1",
                "ai_api_key": "token",
                "ai_model": "Qwen/Qwen2.5-7B-Instruct",
                "ai_vision_model": "Qwen/Qwen3-VL-32B-Instruct",
                "ai_request_timeout_seconds": "90",
                "ai_vision_timeout_seconds": "90",
            },
        )
        assert refresh.status_code == 200
        assert "已刷新 2 个可见模型" in refresh.text
        assert "Qwen/Qwen3-VL-32B-Instruct" in refresh.text

        test = client.post(
            "/api/settings/ai/test",
            data={
                "ai_base_url": "https://api.siliconflow.com/v1",
                "ai_api_key": "token",
                "ai_model": "Qwen/Qwen2.5-7B-Instruct",
                "ai_vision_model": "Qwen/Qwen3-VL-32B-Instruct",
                "ai_request_timeout_seconds": "90",
                "ai_vision_timeout_seconds": "120",
            },
        )
        assert test.status_code == 200
        assert "模型测试部分通过" in test.text
        assert "视觉模型测试失败：权限不足。" in test.text

        save = client.post(
            "/api/settings",
            data={
                "temu_tool_path": "",
                "fangguo_path": "",
                "image_manager_path": "",
                "tume_path": "",
                "ai_base_url": "https://api.siliconflow.com/v1",
                "ai_model": "Qwen/Qwen2.5-7B-Instruct",
                "ai_vision_model": "Qwen/Qwen3-VL-32B-Instruct",
                "ai_api_key": "token",
                "ai_request_timeout_seconds": "45",
                "ai_vision_timeout_seconds": "75",
                "default_browser": "chrome",
                "default_market": "us",
            },
            follow_redirects=False,
        )
        assert save.status_code == 303

    config = load_config(tmp_path / "config.yaml")
    assert config.ai_provider == "siliconflow"
    assert config.ai_base_url == "https://api.siliconflow.com/v1"
    assert config.ai_model == "Qwen/Qwen2.5-7B-Instruct"
    assert config.ai_vision_model == "Qwen/Qwen3-VL-32B-Instruct"
    assert config.ai_api_key == "token"
    assert config.ai_request_timeout_seconds == 45
    assert config.ai_vision_timeout_seconds == 75
