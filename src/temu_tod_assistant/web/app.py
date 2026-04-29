from __future__ import annotations

from datetime import date
import json
import shutil
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import urlencode

from fastapi import FastAPI, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from ..config import AppConfig, dump_config, load_config
from ..db import DuplicateCategoryCodeError, SQLiteRepository
from ..excel import load_competitors
from ..models import CategorySpecRecord, KeywordCandidate, ProductCategoryRecord, SearchTermRecord, SearchTermResultRecord, StoreRecord, TaskRecord
from ..pipeline import TaskPipeline
from ..rules import CategoryRule, MarketRule, RuleSet, load_rules
from ..services.seasonal import SeasonalPlanner
from ..services.siliconflow import SiliconFlowError, SiliconFlowModelService
from ..services.search_terms import DEFAULT_SEARCH_TERM_PROMPT_TEMPLATE, SearchTermAIError, SearchTermAIService
from .forms import CategorySpecForm, LAYOUT_DEFAULTS, ProductCategoryForm, SearchTermForm, StoreForm, TaskWizardForm, slugify_filename

BASE_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

MASTER_DATA_FLASHES = {
    "category_saved": "类目已保存。",
    "category_status_saved": "类目状态已更新。",
    "category_code_exists": "类目编码已存在，请更换后重试。",
    "category_invalid": "类目信息校验失败，请检查必填项。",
    "category_missing": "未找到对应的类目记录。",
    "spec_saved": "规格已保存。",
    "spec_deleted": "规格已删除。",
    "spec_invalid": "规格信息校验失败，请检查必填项和非负数限制。",
}


def create_app(config_path: Path) -> FastAPI:
    app = FastAPI(title="TEMU TOD 本地操作页面")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
    app.state.config_path = config_path
    app.state.templates = templates
    model_service = SiliconFlowModelService()

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request) -> HTMLResponse:
        with runtime_context(app) as runtime:
            tasks = runtime["repo"].list_tasks()
            stores = runtime["repo"].list_stores()
            stats = {
                "store_count": len(stores),
                "task_count": len(tasks),
                "completed_count": sum(1 for item in tasks if item.status == "completed"),
                "active_count": sum(1 for item in tasks if item.status not in {"completed", "failed"}),
            }
            context = {
                "request": request,
                "page_title": "TEMU TOD Console",
                "page_name": "dashboard",
                "quick_categories": _category_cards(runtime["rules"]),
                "recent_tasks": runtime["repo"].list_recent_tasks(),
                "stats": stats,
                "stores": stores,
                "system_warnings": _system_warnings(runtime["config"]),
            }
            return templates.TemplateResponse(request, "index.html", context)

    @app.get("/master-data/categories", response_class=HTMLResponse)
    def master_data_categories(request: Request) -> HTMLResponse:
        with runtime_context(app) as runtime:
            query = str(request.query_params.get("q") or "").strip()
            status_filter = _normalize_category_status_filter(request.query_params.get("status"))
            context = {
                "request": request,
                "page_title": "商品类目管理",
                "page_name": "master-data",
                "categories": runtime["repo"].list_product_categories(query, status_filter),
                "stats": runtime["repo"].get_product_category_stats(),
                "filter_query": query,
                "filter_status": status_filter,
                "flash": MASTER_DATA_FLASHES.get(str(request.query_params.get("flash") or "").strip(), ""),
                "system_warnings": _system_warnings(runtime["config"]),
                "existing_rule_keys": [rule.key for rule in runtime["rules"].categories],
                "status_label_map": _status_label_map(),
                "master_section": "categories",
            }
            return templates.TemplateResponse(request, "master_data_categories.html", context)

    @app.get("/master-data/categories/new", response_class=HTMLResponse)
    def new_master_category(request: Request) -> HTMLResponse:
        with runtime_context(app) as runtime:
            context = _build_category_detail_context(runtime, request, category=None)
            return templates.TemplateResponse(request, "master_data_category_detail.html", context)

    @app.get("/master-data/categories/{category_id}", response_class=HTMLResponse)
    def master_category_detail(request: Request, category_id: str):
        with runtime_context(app) as runtime:
            try:
                category = runtime["repo"].get_product_category(category_id)
            except KeyError:
                return RedirectResponse(url=_with_query("/master-data/categories", flash="category_missing"), status_code=303)
            context = _build_category_detail_context(runtime, request, category=category)
            return templates.TemplateResponse(request, "master_data_category_detail.html", context)

    @app.post("/api/master-data/categories")
    async def save_master_category(request: Request) -> RedirectResponse:
        form = await request.form()
        category_id = str(form.get("category_id") or "").strip()
        with runtime_context(app) as runtime:
            try:
                category_form = ProductCategoryForm.from_form_data(form)
                record = category_form.to_record(runtime["repo"])
                runtime["repo"].save_product_category(record)
                return RedirectResponse(
                    url=_with_query(f"/master-data/categories/{record.category_id}", flash="category_saved"),
                    status_code=303,
                )
            except DuplicateCategoryCodeError:
                return RedirectResponse(
                    url=_category_detail_redirect(category_id, flash="category_code_exists"),
                    status_code=303,
                )
            except ValidationError:
                return RedirectResponse(
                    url=_category_detail_redirect(category_id, flash="category_invalid"),
                    status_code=303,
                )

    @app.post("/api/master-data/categories/{category_id}/status")
    async def update_master_category_status(request: Request, category_id: str) -> RedirectResponse:
        form = await request.form()
        status = _normalize_category_status(form.get("status"))
        with runtime_context(app) as runtime:
            try:
                runtime["repo"].update_product_category_status(category_id, status)
                return RedirectResponse(
                    url=_with_query(f"/master-data/categories/{category_id}", flash="category_status_saved"),
                    status_code=303,
                )
            except KeyError:
                return RedirectResponse(url=_with_query("/master-data/categories", flash="category_missing"), status_code=303)

    @app.post("/api/master-data/categories/{category_id}/specs")
    async def save_master_category_spec(request: Request, category_id: str) -> RedirectResponse:
        form = await request.form()
        spec_id = str(form.get("spec_id") or "").strip()
        with runtime_context(app) as runtime:
            try:
                runtime["repo"].get_product_category(category_id)
                spec_form = CategorySpecForm.from_form_data(form, category_id)
                runtime["repo"].save_category_spec(spec_form.to_record(runtime["repo"]))
                return RedirectResponse(
                    url=_with_query(f"/master-data/categories/{category_id}", flash="spec_saved"),
                    status_code=303,
                )
            except (KeyError, ValidationError):
                return RedirectResponse(
                    url=_with_query(f"/master-data/categories/{category_id}", flash="spec_invalid", spec_id=spec_id),
                    status_code=303,
                )

    @app.post("/api/master-data/categories/{category_id}/specs/{spec_id}/delete")
    def delete_master_category_spec(request: Request, category_id: str, spec_id: str) -> RedirectResponse:
        with runtime_context(app) as runtime:
            try:
                spec = runtime["repo"].get_category_spec(spec_id)
                if spec.category_id == category_id:
                    runtime["repo"].delete_category_spec(spec_id)
                    flash = "spec_deleted"
                else:
                    flash = "spec_invalid"
                return RedirectResponse(
                    url=_with_query(f"/master-data/categories/{category_id}", flash=flash),
                    status_code=303,
                )
            except KeyError:
                return RedirectResponse(
                    url=_with_query(f"/master-data/categories/{category_id}", flash="spec_invalid"),
                    status_code=303,
                )

    @app.get("/master-data/search-terms", response_class=HTMLResponse)
    def search_terms_workbench(request: Request) -> HTMLResponse:
        with runtime_context(app) as runtime:
            context = _build_search_term_workbench_context(runtime, request)
            return templates.TemplateResponse(request, "master_data_search_terms.html", context)

    @app.get("/master-data/search-terms/{search_id}", response_class=HTMLResponse)
    def search_term_detail(request: Request, search_id: str):
        with runtime_context(app) as runtime:
            try:
                record = runtime["repo"].get_search_term(search_id)
            except KeyError:
                return RedirectResponse(url="/master-data/search-terms", status_code=303)
            context = _build_search_term_detail_context(runtime, request, record)
            return templates.TemplateResponse(request, "master_data_search_term_detail.html", context)

    @app.post("/api/master-data/search-terms/generate")
    async def generate_search_terms(request: Request) -> RedirectResponse:
        form = await request.form()
        search_id = ""
        with runtime_context(app) as runtime:
            repo: SQLiteRepository = runtime["repo"]  # type: ignore[assignment]
            rules: RuleSet = runtime["rules"]  # type: ignore[assignment]
            config: AppConfig = runtime["config"]  # type: ignore[assignment]
            service = SearchTermAIService(config)
            search_id = repo.generate_next_search_id()
            image_path = await _persist_search_term_image(config, search_id, form.get("product_image"))
            record: SearchTermRecord | None = None
            results: list[SearchTermResultRecord] = []
            try:
                search_form = SearchTermForm.from_form_data(form)
                market_rule = rules.resolve_market(search_form.market)
                holiday_name = _resolve_search_term_holiday(search_form, market_rule)
                category_value = search_form.resolved_category_value()
                if search_form.mode == "image" and image_path is None:
                    raise ValueError("图片模式必须上传商品图片。")
                rendered_prompt = service.render_prompt(
                    search_form.prompt_template,
                    market_rule,
                    category_value,
                    search_form.requested_count,
                    holiday_name,
                )
                generation = service.generate(
                    mode=search_form.mode,
                    rendered_prompt=rendered_prompt,
                    requested_count=search_form.requested_count,
                    image_path=image_path,
                )
                record = SearchTermRecord(
                    search_id=search_id,
                    mode=search_form.mode,
                    market=search_form.market,
                    category_value=category_value,
                    holiday_enabled=search_form.holiday_enabled,
                    holiday_name=holiday_name,
                    requested_count=search_form.requested_count,
                    prompt_template=search_form.prompt_template,
                    rendered_prompt=rendered_prompt,
                    image_path=str(image_path.relative_to(config.resolved_workspace_root)) if image_path else "",
                    status="completed",
                    error_message=generation.warning_message,
                )
                results = [
                    SearchTermResultRecord(
                        result_id=f"{search_id}-R{index:03d}",
                        search_id=search_id,
                        rank=index,
                        english_keyword=item["english_keyword"],
                        chinese_explanation=item["chinese_explanation"],
                        subject_tag=item["subject_tag"],
                        style_tag=item["style_tag"],
                    )
                    for index, item in enumerate(generation.results, start=1)
                ]
            except (ValidationError, KeyError, ValueError, SearchTermAIError) as exc:
                prompt_template = str(form.get("prompt_template") or DEFAULT_SEARCH_TERM_PROMPT_TEMPLATE).strip() or DEFAULT_SEARCH_TERM_PROMPT_TEMPLATE
                fallback_market = str(form.get("market") or config.default_market).strip() or config.default_market
                fallback_category = (
                    str(form.get("manual_category_value") or "").strip()
                    or str(form.get("category_value") or "").strip()
                )
                fallback_holiday_enabled = bool(form.get("holiday_enabled"))
                fallback_holiday_name = str(form.get("holiday_name") or "").strip()
                try:
                    fallback_requested_count = int(str(form.get("requested_count") or "6").strip() or "6")
                except ValueError:
                    fallback_requested_count = 6
                try:
                    market_rule = rules.resolve_market(fallback_market)
                    rendered_prompt = service.render_prompt(
                        prompt_template,
                        market_rule,
                        fallback_category or "未指定类目",
                        fallback_requested_count,
                        fallback_holiday_name if fallback_holiday_enabled else "",
                    )
                except Exception:
                    rendered_prompt = prompt_template
                record = SearchTermRecord(
                    search_id=search_id,
                    mode=str(form.get("mode") or "category").strip() or "category",
                    market=fallback_market,
                    category_value=fallback_category,
                    holiday_enabled=fallback_holiday_enabled,
                    holiday_name=fallback_holiday_name if fallback_holiday_enabled else "",
                    requested_count=fallback_requested_count,
                    prompt_template=prompt_template,
                    rendered_prompt=rendered_prompt,
                    image_path=str(image_path.relative_to(config.resolved_workspace_root)) if image_path else "",
                    status="failed",
                    error_message=str(exc),
                )
            repo.save_search_term(record)
            repo.replace_search_term_results(search_id, results)
            return RedirectResponse(url=f"/master-data/search-terms/{search_id}", status_code=303)

    @app.get("/tasks/new", response_class=HTMLResponse)
    def new_task(request: Request) -> HTMLResponse:
        with runtime_context(app) as runtime:
            stores = runtime["repo"].list_stores()
            category_cards = _category_cards(runtime["rules"])
            selected_category = request.query_params.get("category") or (category_cards[0]["key"] if category_cards else "")
            selected_market = request.query_params.get("market") or runtime["config"].default_market
            selected_store_id = request.query_params.get("store_id") or (stores[0].store_id if stores else "")
            flash_map = {
                "invalid_task_form": "任务表单有必填项没选中，系统已经回到向导页，请确认店铺和类目后再提交。",
            }
            context = {
                "request": request,
                "page_title": "新建任务",
                "page_name": "tasks",
                "stores": stores,
                "store_ui": {
                    store.store_id: {
                        "store_name": store.store_name,
                        "browser_profile": store.browser_profile,
                        "template_store_name": store.template_store_name,
                        "warehouse_target": store.warehouse_target,
                        "mockup_pack_id": store.mockup_pack_id,
                        "operator_note": store.operator_note,
                    }
                    for store in stores
                },
                "categories": category_cards,
                "markets": _market_cards(runtime["rules"]),
                "category_ui": _category_ui(runtime["rules"]),
                "market_ui": _market_ui(runtime["rules"]),
                "layout_defaults": LAYOUT_DEFAULTS,
                "selected_category": selected_category,
                "selected_market": selected_market,
                "selected_store_id": selected_store_id,
                "holiday_tag": request.query_params.get("holiday") or "",
                "flash": flash_map.get(request.query_params.get("flash") or "", ""),
                "system_warnings": _system_warnings(runtime["config"]),
                "default_browser": runtime["config"].default_browser,
                "default_market": runtime["config"].default_market,
                "initial_form": {
                    "keyword_count": 3,
                    "images_per_keyword": 2,
                    "image_mode": "both",
                    "run_mode": "preview_then_run",
                },
            }
            return templates.TemplateResponse(request, "task_new.html", context)

    @app.post("/api/tasks/preview", response_class=HTMLResponse)
    async def preview_task(request: Request) -> HTMLResponse:
        form = await request.form()
        with runtime_context(app) as runtime:
            try:
                wizard = TaskWizardForm.from_form_data(form)
                preview = _build_preview(runtime["pipeline"], runtime["repo"], runtime["rules"], wizard, _upload_name(form.get("seed_image")))
                context = {"request": request, **preview}
                return templates.TemplateResponse(request, "partials/task_preview.html", context)
            except (ValidationError, KeyError, ValueError) as exc:
                return templates.TemplateResponse(
                    request,
                    "partials/task_preview.html",
                    {
                        "error_message": str(exc),
                        "preview_task": None,
                        "approved_keywords": [],
                        "keyword_candidates": [],
                    },
                    status_code=400,
                )

    @app.post("/api/tasks")
    async def create_task(request: Request) -> RedirectResponse:
        form = await request.form()
        intent = str(form.get("intent") or "save").strip()
        with runtime_context(app) as runtime:
            try:
                wizard = TaskWizardForm.from_form_data(form)
                category_rule = runtime["rules"].resolve_category(wizard.category_template)
                market_rule = runtime["rules"].resolve_market(wizard.market)
                task_id = runtime["repo"].generate_next_task_id()
                uploaded_path = await _persist_seed_image(runtime["config"], task_id, form.get("seed_image")) if wizard.seed_mode == "reference_image" else None
                task = wizard.to_task_record(task_id, category_rule, market_rule, uploaded_path)
                runtime["repo"].save_task(task)
                preview = _build_preview(runtime["pipeline"], runtime["repo"], runtime["rules"], wizard, str(uploaded_path or ""))
                selected_keywords = wizard.approved_keywords or preview["approved_keywords"]
                runtime["repo"].save_keyword_candidates(task.task_id, preview["keyword_candidates"])
                runtime["repo"].approve_keywords(task.task_id, selected_keywords)
                if intent == "save_run":
                    runtime["pipeline"].run_task(task.task_id, auto_approve=True, live=not runtime["config"].dry_run)
                return RedirectResponse(url=f"/tasks/{task.task_id}", status_code=303)
            except (ValidationError, KeyError, ValueError):
                return RedirectResponse(url="/tasks/new?flash=invalid_task_form", status_code=303)

    @app.post("/api/tasks/{task_id}/run")
    def run_task(request: Request, task_id: str) -> RedirectResponse:
        with runtime_context(app) as runtime:
            runtime["pipeline"].run_task(task_id, auto_approve=True, live=not runtime["config"].dry_run)
            return RedirectResponse(url=f"/tasks/{task_id}", status_code=303)

    @app.post("/api/tasks/{task_id}/keywords")
    async def update_task_keywords(request: Request, task_id: str) -> RedirectResponse:
        form = await request.form()
        approved = [str(item).strip() for item in form.getlist("approved_keywords") if str(item).strip()]
        with runtime_context(app) as runtime:
            runtime["repo"].approve_keywords(task_id, approved)
            return RedirectResponse(url=f"/tasks/{task_id}", status_code=303)

    @app.get("/tasks/{task_id}", response_class=HTMLResponse)
    def task_detail(request: Request, task_id: str) -> HTMLResponse:
        with runtime_context(app) as runtime:
            task = runtime["repo"].get_task(task_id)
            store = runtime["repo"].get_store(task.store_id)
            summary = next((item for item in runtime["repo"].list_tasks() if item.task_id == task_id), None)
            category_rule = runtime["rules"].resolve_category(task.category_template)
            market_rule = runtime["rules"].resolve_market(task.market)
            manifest = _load_manifest(summary.manifest_path if summary else None)
            run_summary = _load_run_summary(runtime["config"], task_id)
            output_files = _list_output_files(runtime["config"], task_id)
            context = {
                "request": request,
                "page_title": f"任务 {task_id}",
                "page_name": "tasks",
                "task": task,
                "store": store,
                "task_summary": summary,
                "category_rule": category_rule,
                "market_rule": market_rule,
                "manifest": manifest,
                "run_summary": run_summary,
                "keyword_candidates": runtime["repo"].get_keyword_candidates(task_id),
                "task_events": runtime["repo"].get_task_events(task_id),
                "output_files": output_files,
                "system_warnings": _system_warnings(runtime["config"]),
                "next_steps": _next_steps(manifest, run_summary, summary),
            }
            return templates.TemplateResponse(request, "task_detail.html", context)

    @app.get("/settings", response_class=HTMLResponse)
    def settings(request: Request) -> HTMLResponse:
        with runtime_context(app) as runtime:
            store_id = request.query_params.get("store_id")
            editing_store = None
            if store_id:
                try:
                    editing_store = runtime["repo"].get_store(store_id)
                except KeyError:
                    editing_store = None
            flash_map = {
                "store_saved": "店铺卡已保存。",
                "settings_saved": "系统设置已保存。",
                "competitors_saved": "竞品表已导入。",
                "competitors_missing": "没有选中要导入的 competitors.xlsx。",
            }
            context = {
                "request": request,
                "page_title": "设置",
                "page_name": "settings",
                "config": runtime["config"],
                "stores": runtime["repo"].list_stores(),
                "editing_store": editing_store,
                "system_warnings": _system_warnings(runtime["config"]),
                "flash": flash_map.get(request.query_params.get("flash") or "", ""),
                "ai_config_context": _build_ai_config_context(runtime["config"]),
            }
            return templates.TemplateResponse(request, "settings.html", context)

    @app.post("/api/stores")
    async def save_store(request: Request) -> RedirectResponse:
        form = await request.form()
        with runtime_context(app) as runtime:
            store_form = StoreForm.from_form_data(form)
            runtime["repo"].save_store(store_form.to_record(runtime["repo"]))
            return RedirectResponse(url="/settings?flash=store_saved", status_code=303)

    @app.post("/api/settings")
    async def save_settings(request: Request) -> RedirectResponse:
        form = await request.form()
        with runtime_context(app) as runtime:
            config = runtime["config"]
            updated = config.model_copy(
                update={
                    "temu_tool_path": _path_or_none(form.get("temu_tool_path")),
                    "fangguo_path": _path_or_none(form.get("fangguo_path")),
                    "image_manager_path": _path_or_none(form.get("image_manager_path")),
                    "tume_path": _path_or_none(form.get("tume_path")),
                    "ai_base_url": _text_or_none(form.get("ai_base_url")),
                    "ai_model": _text_or_none(form.get("ai_model")),
                    "ai_vision_model": _text_or_none(form.get("ai_vision_model")),
                    "ai_api_key": _text_or_none(form.get("ai_api_key")),
                    "ai_request_timeout_seconds": _int_or_default(form.get("ai_request_timeout_seconds"), config.ai_request_timeout_seconds),
                    "ai_vision_timeout_seconds": _int_or_default(form.get("ai_vision_timeout_seconds"), config.ai_vision_timeout_seconds),
                    "dry_run": bool(form.get("dry_run")),
                    "default_browser": str(form.get("default_browser") or config.default_browser).strip(),
                    "default_market": str(form.get("default_market") or config.default_market).strip(),
                }
            )
            dump_config(updated, app.state.config_path)
            return RedirectResponse(url="/settings?flash=settings_saved", status_code=303)

    @app.post("/api/settings/ai/models", response_class=HTMLResponse)
    async def refresh_ai_models(request: Request) -> HTMLResponse:
        form = await request.form()
        with runtime_context(app) as runtime:
            config = runtime["config"]
            base_url = str(form.get("ai_base_url") or config.ai_base_url or "").strip()
            api_key = str(form.get("ai_api_key") or config.ai_api_key or "").strip()
            context = _build_ai_config_context(
                config,
                ai_base_url=base_url,
                ai_api_key=api_key,
                ai_model=str(form.get("ai_model") or config.ai_model or "").strip(),
                ai_vision_model=str(form.get("ai_vision_model") or config.ai_vision_model or "").strip(),
                ai_request_timeout_seconds=_int_or_default(form.get("ai_request_timeout_seconds"), config.ai_request_timeout_seconds),
                ai_vision_timeout_seconds=_int_or_default(form.get("ai_vision_timeout_seconds"), config.ai_vision_timeout_seconds),
            )
            try:
                models = model_service.list_models(base_url=base_url, api_key=api_key)
                context["available_models"] = models
                context["ai_status"] = {"level": "info", "message": f"已刷新 {len(models)} 个可见模型。"}
            except SiliconFlowError as exc:
                context["ai_status"] = {"level": "error", "message": str(exc)}
            return templates.TemplateResponse(request, "partials/settings_ai_panel.html", context)

    @app.post("/api/settings/ai/test", response_class=HTMLResponse)
    async def test_ai_models(request: Request) -> HTMLResponse:
        form = await request.form()
        with runtime_context(app) as runtime:
            config = runtime["config"]
            base_url = str(form.get("ai_base_url") or config.ai_base_url or "").strip()
            api_key = str(form.get("ai_api_key") or config.ai_api_key or "").strip()
            ai_model = str(form.get("ai_model") or config.ai_model or "").strip()
            ai_vision_model = str(form.get("ai_vision_model") or config.ai_vision_model or "").strip()
            request_timeout = _int_or_default(form.get("ai_request_timeout_seconds"), config.ai_request_timeout_seconds)
            vision_timeout = _int_or_default(form.get("ai_vision_timeout_seconds"), config.ai_vision_timeout_seconds)
            context = _build_ai_config_context(
                config,
                ai_base_url=base_url,
                ai_api_key=api_key,
                ai_model=ai_model,
                ai_vision_model=ai_vision_model,
                ai_request_timeout_seconds=request_timeout,
                ai_vision_timeout_seconds=vision_timeout,
            )
            try:
                context["available_models"] = model_service.list_models(base_url=base_url, api_key=api_key)
            except SiliconFlowError:
                context["available_models"] = []
            try:
                result = model_service.test_models(
                    base_url=base_url,
                    api_key=api_key,
                    text_model=ai_model,
                    vision_model=ai_vision_model,
                    request_timeout_seconds=request_timeout,
                    vision_timeout_seconds=vision_timeout,
                )
                context["ai_test_result"] = result
                if result.text_ok and result.vision_ok:
                    context["ai_status"] = {"level": "info", "message": "文本模型和视觉模型都已通过连接测试。"}
                elif result.text_ok or result.vision_ok:
                    context["ai_status"] = {"level": "warning", "message": "模型测试部分通过，请检查失败项后再保存。"}
                else:
                    context["ai_status"] = {"level": "error", "message": "文本模型和视觉模型都未通过测试。"}
            except SiliconFlowError as exc:
                context["ai_status"] = {"level": "error", "message": str(exc)}
            return templates.TemplateResponse(request, "partials/settings_ai_panel.html", context)

    @app.post("/api/competitors/import")
    async def import_competitors(request: Request) -> RedirectResponse:
        form = await request.form()
        uploaded = form.get("competitors_file")
        if not isinstance(uploaded, UploadFile) or not uploaded.filename:
            return RedirectResponse(url="/settings?flash=competitors_missing", status_code=303)
        with runtime_context(app) as runtime:
            target = runtime["config"].resolved_workspace_root / "competitors.xlsx"
            with target.open("wb") as file:
                shutil.copyfileobj(uploaded.file, file)
            competitors = load_competitors(target)
            runtime["repo"].replace_competitors(competitors)
            return RedirectResponse(url="/settings?flash=competitors_saved", status_code=303)

    return app


@contextmanager
def runtime_context(app: FastAPI) -> Iterator[dict[str, object]]:
    config_path: Path = app.state.config_path
    config = load_config(config_path)
    rules = load_rules(config.resolved_workspace_root / "category_rules.yaml", config.resolved_workspace_root / "market_calendar.yaml")
    repo = SQLiteRepository(config.resolved_database_path)
    pipeline = TaskPipeline(config, repo, rules)
    try:
        yield {"config": config, "rules": rules, "repo": repo, "pipeline": pipeline}
    finally:
        repo.close()


def _build_preview(
    pipeline: TaskPipeline,
    repository: SQLiteRepository,
    rules: RuleSet,
    wizard: TaskWizardForm,
    upload_name: str,
) -> dict[str, object]:
    category_rule = rules.resolve_category(wizard.category_template)
    market_rule = rules.resolve_market(wizard.market)
    preview_task = TaskRecord(
        task_id="PREVIEW",
        store_id=wizard.store_id,
        market=market_rule.key,
        category_template=category_rule.key,
        seed_input=wizard.resolved_seed_input(category_rule, Path(upload_name) if upload_name else None),
        keyword_count=wizard.keyword_count or 3,
        images_per_keyword=wizard.images_per_keyword or 2,
        layout=wizard.resolved_layout(),
        holiday_tag=wizard.holiday_tag,
        publish_deadline=wizard.resolved_publish_deadline(market_rule),
        image_mode=wizard.image_mode or "both",
        notes=wizard.notes,
    )
    competitors = repository.get_competitors(preview_task.market, category_rule.key)
    keyword_candidates = pipeline.ai.generate_keyword_candidates(preview_task, category_rule, market_rule, competitors)
    previewed_candidates: list[KeywordCandidate] = []
    for item in keyword_candidates:
        preview_result = pipeline.collector.preview_keyword(item.keyword)
        previewed_candidates.append(
            KeywordCandidate(
                keyword=item.keyword,
                reason=item.reason,
                preview_url=preview_result.preview_url,
                preview_count=preview_result.preview_count,
                approved=False,
            )
        )
    approved = wizard.approved_keywords or [item.keyword for item in previewed_candidates[: max(1, wizard.keyword_count)]]
    approved_set = set(approved)
    previewed_candidates = [
        KeywordCandidate(
            keyword=item.keyword,
            reason=item.reason,
            preview_url=item.preview_url,
            preview_count=item.preview_count,
            approved=item.keyword in approved_set,
        )
        for item in previewed_candidates
    ]
    title_candidates = pipeline.ai.generate_title_candidates(preview_task, category_rule, market_rule, approved)
    seasonal_plan = SeasonalPlanner().build_task_plan(preview_task, market_rule, category_rule)
    return {
        "preview_task": preview_task,
        "store": repository.get_store(wizard.store_id),
        "category_rule": category_rule,
        "market_rule": market_rule,
        "keyword_candidates": previewed_candidates,
        "approved_keywords": approved,
        "title_candidates": title_candidates,
        "seasonal_plan": seasonal_plan,
        "recommended_deadline": preview_task.publish_deadline.isoformat() if preview_task.publish_deadline else "",
        "error_message": "",
    }


def _build_category_detail_context(
    runtime: dict[str, object],
    request: Request,
    category: ProductCategoryRecord | None,
) -> dict[str, object]:
    repo: SQLiteRepository = runtime["repo"]  # type: ignore[assignment]
    rules: RuleSet = runtime["rules"]  # type: ignore[assignment]
    config: AppConfig = runtime["config"]  # type: ignore[assignment]
    spec_id = str(request.query_params.get("spec_id") or "").strip()
    specs = repo.list_category_specs(category.category_id) if category else []
    editing_spec: CategorySpecRecord | None = None
    if category and spec_id:
        try:
            candidate = repo.get_category_spec(spec_id)
            if candidate.category_id == category.category_id:
                editing_spec = candidate
        except KeyError:
            editing_spec = None
    matched_rule = None
    if category:
        matched_rule = next((rule for rule in rules.categories if rule.key.lower() == category.category_code.lower()), None)
    return {
        "request": request,
        "page_title": "新建商品类目" if category is None else category.category_name,
        "page_name": "master-data",
        "category": category,
        "specs": specs,
        "editing_spec": editing_spec,
        "flash": MASTER_DATA_FLASHES.get(str(request.query_params.get("flash") or "").strip(), ""),
        "system_warnings": _system_warnings(config),
        "existing_rule_keys": [rule.key for rule in rules.categories],
        "matched_rule": matched_rule,
        "status_label_map": _status_label_map(),
        "master_section": "categories",
    }


def _build_search_term_workbench_context(runtime: dict[str, object], request: Request) -> dict[str, object]:
    repo: SQLiteRepository = runtime["repo"]  # type: ignore[assignment]
    rules: RuleSet = runtime["rules"]  # type: ignore[assignment]
    config: AppConfig = runtime["config"]  # type: ignore[assignment]
    history = repo.list_search_terms(limit=20)
    return {
        "request": request,
        "page_title": "搜索词管理",
        "page_name": "master-data",
        "master_section": "search-terms",
        "default_market": config.default_market,
        "category_options": _search_term_category_options(repo, rules),
        "market_cards": _market_cards(rules),
        "market_label_map": _market_label_map(rules),
        "upcoming_holiday_map": _future_holiday_map(rules),
        "history": history,
        "recent_history": history[:6],
        "default_prompt_template": DEFAULT_SEARCH_TERM_PROMPT_TEMPLATE,
        "system_warnings": _system_warnings(config),
        "ai_warnings": _search_term_ai_warnings(config),
    }


def _build_search_term_detail_context(runtime: dict[str, object], request: Request, record: SearchTermRecord) -> dict[str, object]:
    repo: SQLiteRepository = runtime["repo"]  # type: ignore[assignment]
    rules: RuleSet = runtime["rules"]  # type: ignore[assignment]
    config: AppConfig = runtime["config"]  # type: ignore[assignment]
    return {
        "request": request,
        "page_title": f"搜索记录 {record.search_id}",
        "page_name": "master-data",
        "master_section": "search-terms",
        "search_record": record,
        "search_results": repo.get_search_term_results(record.search_id),
        "recent_history": repo.list_search_terms(limit=8),
        "market_label_map": _market_label_map(rules),
        "upcoming_holiday_map": _future_holiday_map(rules),
        "system_warnings": _system_warnings(config),
        "ai_warnings": _search_term_ai_warnings(config),
    }


def _build_ai_config_context(
    config: AppConfig,
    *,
    ai_base_url: str | None = None,
    ai_api_key: str | None = None,
    ai_model: str | None = None,
    ai_vision_model: str | None = None,
    ai_request_timeout_seconds: int | None = None,
    ai_vision_timeout_seconds: int | None = None,
) -> dict[str, object]:
    provider = (config.ai_provider or "siliconflow").strip() or "siliconflow"
    return {
        "ai_provider": provider,
        "ai_provider_label": "硅基流动 / SiliconFlow",
        "ai_base_url": ai_base_url if ai_base_url is not None else (config.ai_base_url or ""),
        "ai_api_key": ai_api_key if ai_api_key is not None else (config.ai_api_key or ""),
        "ai_model": ai_model if ai_model is not None else (config.ai_model or ""),
        "ai_vision_model": ai_vision_model if ai_vision_model is not None else (config.ai_vision_model or ""),
        "ai_request_timeout_seconds": ai_request_timeout_seconds if ai_request_timeout_seconds is not None else config.ai_request_timeout_seconds,
        "ai_vision_timeout_seconds": ai_vision_timeout_seconds if ai_vision_timeout_seconds is not None else config.ai_vision_timeout_seconds,
        "default_text_model": SiliconFlowModelService.DEFAULT_TEXT_MODEL,
        "default_vision_model": SiliconFlowModelService.DEFAULT_VISION_MODEL,
        "api_key_masked": _masked_secret(config.ai_api_key),
        "api_key_configured": bool((config.ai_api_key or "").strip()),
        "available_models": [],
        "ai_status": None,
        "ai_test_result": None,
    }


def _category_cards(rules: RuleSet) -> list[dict[str, object]]:
    return [
        {
            "key": rule.key,
            "display_name": rule.display_name,
            "subjects": rule.sample_subjects[:3],
            "styles": rule.sample_styles[:3],
        }
        for rule in rules.categories
    ]


def _market_cards(rules: RuleSet) -> list[dict[str, object]]:
    return [
        {
            "key": market.key,
            "display_name": market.display_name,
            "holidays": [item.name for item in market.holiday_windows[:4]],
        }
        for market in rules.markets
    ]


def _category_ui(rules: RuleSet) -> dict[str, dict[str, object]]:
    return {
        rule.key: {
            "display_name": rule.display_name,
            "sample_subjects": rule.sample_subjects,
            "sample_styles": rule.sample_styles,
            "warnings": rule.special_warnings,
            "mockup_notes": rule.mockup_notes,
        }
        for rule in rules.categories
    }


def _market_ui(rules: RuleSet) -> dict[str, dict[str, object]]:
    return {
        market.key: {
            "display_name": market.display_name,
            "holiday_windows": [
                {"name": item.name, "month_day": item.month_day, "lead_days": item.lead_days}
                for item in market.holiday_windows
            ],
            "style_notes": market.style_notes,
        }
        for market in rules.markets
    }


def _market_label_map(rules: RuleSet) -> dict[str, str]:
    return {market.key: market.display_name for market in rules.markets}


def _search_term_category_options(repo: SQLiteRepository, rules: RuleSet) -> list[dict[str, str]]:
    active_categories = repo.list_product_categories(status="active")
    if active_categories:
        return [
            {
                "value": category.category_name,
                "label": category.category_name,
                "meta": category.category_code,
                "source": "基础数据",
            }
            for category in active_categories
        ]
    return [
        {
            "value": rule.display_name,
            "label": rule.display_name,
            "meta": rule.key,
            "source": "规则类目",
        }
        for rule in rules.categories
    ]


def _future_holiday_map(rules: RuleSet, reference_date: date | None = None) -> dict[str, list[dict[str, object]]]:
    today = reference_date or date.today()
    data: dict[str, list[dict[str, object]]] = {}
    for market in rules.markets:
        items: list[dict[str, object]] = []
        for holiday in market.holiday_windows:
            holiday_date = date(today.year, *map(int, holiday.month_day.split("-")))
            if holiday_date < today:
                holiday_date = date(today.year + 1, *map(int, holiday.month_day.split("-")))
            items.append(
                {
                    "name": holiday.name,
                    "month_day": holiday.month_day,
                    "holiday_date": holiday_date.isoformat(),
                    "days_left": (holiday_date - today).days,
                    "lead_days": holiday.lead_days,
                    "suggested_tags": holiday.suggested_tags[:4],
                }
            )
        data[market.key] = sorted(items, key=lambda item: item["holiday_date"])
    return data


def _resolve_search_term_holiday(search_form: SearchTermForm, market_rule: MarketRule) -> str:
    if not search_form.holiday_enabled:
        return ""
    upcoming_names = {item.name for item in market_rule.holiday_windows}
    if search_form.holiday_name not in upcoming_names:
        raise ValueError("当前市场下未找到所选节日，请重新选择。")
    return search_form.holiday_name


def _search_term_ai_warnings(config: AppConfig) -> list[str]:
    warnings: list[str] = []
    if not config.ai_base_url:
        warnings.append("搜索词管理尚未配置硅基流动 Base URL。")
    if not config.ai_model:
        warnings.append("文本模式尚未配置硅基流动文本模型。")
    if not config.ai_vision_model:
        warnings.append("图片模式尚未配置硅基流动视觉模型。")
    if not (config.ai_api_key or ""):
        warnings.append("请先到设置页补充硅基流动 API Key，或设置 OPENAI_API_KEY。")
    return warnings


def _system_warnings(config: AppConfig) -> list[str]:
    warnings: list[str] = []
    if not config.temu_tool_path:
        warnings.append("Temu 管理工具路径未配置，发布任务包只能先生成文件。")
    if not config.image_manager_path:
        warnings.append("图管家路径未配置，图片整理暂时只会生成任务单。")
    if not config.tume_path:
        warnings.append("TUME 路径未配置，侵权检测暂时只会生成待办清单。")
    if not config.fangguo_path:
        warnings.append("方果路径未配置，发货衔接暂时只会生成占位文件。")
    if config.dry_run:
        warnings.append("当前为 dry-run 模式，运行任务时会生成占位图而不是真实采集。")
    return warnings


def _upload_name(value: object) -> str:
    return str(getattr(value, "filename", "") or "").strip()


async def _persist_seed_image(config: AppConfig, task_id: str, uploaded: object) -> Path | None:
    filename = _upload_name(uploaded)
    file_obj = getattr(uploaded, "file", None)
    if not filename or file_obj is None:
        return None
    target_dir = config.resolved_workspace_root / "uploads" / task_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / slugify_filename(filename)
    with target.open("wb") as file:
        shutil.copyfileobj(file_obj, file)
    return target


async def _persist_search_term_image(config: AppConfig, search_id: str, uploaded: object) -> Path | None:
    filename = _upload_name(uploaded)
    file_obj = getattr(uploaded, "file", None)
    if not filename or file_obj is None:
        return None
    target_dir = config.resolved_workspace_root / "uploads" / "search_terms" / search_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / slugify_filename(filename)
    with target.open("wb") as file:
        shutil.copyfileobj(file_obj, file)
    return target


def _load_manifest(manifest_path: Path | None) -> dict[str, object] | None:
    if manifest_path is None or not manifest_path.exists():
        return None
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _load_run_summary(config: AppConfig, task_id: str) -> dict[str, object] | None:
    path = config.resolved_output_root / task_id / "logs" / "run_summary.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _list_output_files(config: AppConfig, task_id: str) -> list[str]:
    root = config.resolved_output_root / task_id
    if not root.exists():
        return []
    return [str(path.relative_to(config.resolved_workspace_root)) for path in sorted(root.rglob("*")) if path.is_file()]


def _next_steps(manifest: dict[str, object] | None, run_summary: dict[str, object] | None, summary: object | None) -> list[str]:
    if summary is None:
        return ["先在设置页配置店铺，再创建任务。"]
    if manifest is None:
        return ["任务已保存，先检查关键词预览，再点击运行任务。"]
    issues = len(manifest.get("validation_issues", [])) if manifest else 0
    if issues:
        return ["先处理验证告警，再把图片送入图管家或 TUME。", "检查 publish_pack 里的任务单是否符合当前店铺流程。"]
    return ["查看 publish_pack 摘要并继续发布。", "如果要真实采集，请到设置页关闭 dry-run 后重跑。"]


def _normalize_category_status_filter(value: object) -> str:
    text = str(value or "").strip().lower()
    if text in {"active", "inactive", "all"}:
        return text
    return "active"


def _normalize_category_status(value: object) -> str:
    return "inactive" if str(value or "").strip().lower() == "inactive" else "active"


def _status_label_map() -> dict[str, str]:
    return {"active": "启用", "inactive": "停用"}


def _category_detail_redirect(category_id: str, flash: str) -> str:
    if category_id:
        return _with_query(f"/master-data/categories/{category_id}", flash=flash)
    return _with_query("/master-data/categories/new", flash=flash)


def _with_query(path: str, **params: str) -> str:
    filtered = {key: value for key, value in params.items() if value}
    if not filtered:
        return path
    return f"{path}?{urlencode(filtered)}"


def _path_or_none(value: object) -> Path | None:
    text = str(value or "").strip()
    return Path(text) if text else None


def _text_or_none(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def _int_or_default(value: object, default: int) -> int:
    try:
        parsed = int(str(value or "").strip())
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _masked_secret(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        return "未保存"
    if len(text) <= 8:
        return "*" * len(text)
    return f"{text[:3]}{'*' * max(4, len(text) - 6)}{text[-3:]}"
