from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    chrome_profile_path: Path
    edge_profile_path: Path
    download_root: Path
    retry_limit: int = 3
    scroll_step: int = 1500
    dedupe_threshold: int = 6
    default_layout: str = "Any"
    magic_region_priority: list[str] = Field(default_factory=lambda: ["US", "CA", "DE"])
    ai_provider: str = "siliconflow"
    ai_base_url: str | None = "https://api.siliconflow.cn/v1"
    ai_model: str | None = "Qwen/Qwen2.5-7B-Instruct"
    ai_vision_model: str | None = "Qwen/Qwen3-VL-32B-Instruct"
    ai_api_key: str | None = None
    ai_request_timeout_seconds: int = 90
    ai_vision_timeout_seconds: int = 90
    temu_tool_path: Path | None = None
    fangguo_path: Path | None = None
    image_manager_path: Path | None = None
    tume_path: Path | None = None
    workspace_root: Path = Path(".")
    database_path: Path = Path(".temu_tod.db")
    output_root: Path = Path("output")
    dry_run: bool = True
    default_browser: str = "chrome"
    default_market: str = "us"
    browser_timeout_ms: int = 30000
    collector_base_url: str = "https://www.midjourney.com/explore"
    search_url_template: str = "https://www.midjourney.com/explore?tab=top&q={query}"
    mj_search_input_selector: str = "input[type='search']"
    mj_images_tab_selector: str = "text=Images"
    mj_image_selector: str = "img"
    mj_login_hint_selector: str = "text=Sign in"
    mj_results_wait_selector: str = "img"
    manual_checkpoint_timeout_seconds: int = 900

    @property
    def resolved_workspace_root(self) -> Path:
        return self.workspace_root.expanduser().resolve()

    @property
    def resolved_database_path(self) -> Path:
        path = self.database_path.expanduser()
        if not path.is_absolute():
            path = self.resolved_workspace_root / path
        return path.resolve()

    @property
    def resolved_output_root(self) -> Path:
        path = self.output_root.expanduser()
        if not path.is_absolute():
            path = self.resolved_workspace_root / path
        return path.resolve()

    def resolve_path(self, value: Path | None) -> Path | None:
        if value is None:
            return None
        path = value.expanduser()
        if not path.is_absolute():
            path = self.resolved_workspace_root / path
        return path.resolve()


def load_config(path: Path) -> AppConfig:
    with path.open("r", encoding="utf-8") as file:
        raw: dict[str, Any] = yaml.safe_load(file) or {}
    base_dir = path.parent.resolve()
    config = AppConfig(**raw)
    workspace_value = config.workspace_root.expanduser()
    if not workspace_value.is_absolute():
        workspace_value = (base_dir / workspace_value).resolve()
    config.workspace_root = workspace_value
    config.download_root = _resolve_against_base(config.download_root, config.workspace_root) or config.resolved_workspace_root / "downloads"
    config.chrome_profile_path = _resolve_against_base(config.chrome_profile_path, config.workspace_root) or config.resolved_workspace_root / "profiles" / "chrome"
    config.edge_profile_path = _resolve_against_base(config.edge_profile_path, config.workspace_root) or config.resolved_workspace_root / "profiles" / "edge"
    config.database_path = _resolve_against_base(config.database_path, config.workspace_root) or config.resolved_workspace_root / ".temu_tod.db"
    config.output_root = _resolve_against_base(config.output_root, config.workspace_root) or config.resolved_workspace_root / "output"
    config.temu_tool_path = _resolve_against_base(config.temu_tool_path, config.workspace_root)
    config.fangguo_path = _resolve_against_base(config.fangguo_path, config.workspace_root)
    config.image_manager_path = _resolve_against_base(config.image_manager_path, config.workspace_root)
    config.tume_path = _resolve_against_base(config.tume_path, config.workspace_root)
    return config


def _resolve_against_base(value: Path | None, base_dir: Path) -> Path | None:
    if value is None:
        return None
    path = value.expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def dump_config(config: AppConfig, path: Path) -> None:
    data = config.model_dump(mode="json")
    with path.open("w", encoding="utf-8") as file:
        yaml.safe_dump(data, file, allow_unicode=True, sort_keys=False)
