from __future__ import annotations

import json
import threading
import webbrowser
from importlib import resources
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from .config import load_config
from .db import SQLiteRepository
from .excel import ensure_templates, load_competitors, load_stores, load_tasks
from .pipeline import TaskPipeline
from .rules import load_rules
from .services.seasonal import SeasonalPlanner
from .web.app import create_app

app = typer.Typer(help="TEMU TOD assistant for collection, drafting, and publish-pack orchestration.")
console = Console()


def _write_asset(asset_name: str, target: Path) -> None:
    content = resources.files("temu_tod_assistant.assets").joinpath(asset_name).read_text(encoding="utf-8")
    target.write_text(content, encoding="utf-8")


def _bootstrap_workspace(workdir: Path) -> None:
    workdir.mkdir(parents=True, exist_ok=True)
    for relative in ["profiles/chrome", "profiles/edge", "downloads", "output", "uploads"]:
        (workdir / relative).mkdir(parents=True, exist_ok=True)
    config_path = workdir / "config.yaml"
    category_path = workdir / "category_rules.yaml"
    market_path = workdir / "market_calendar.yaml"
    if not config_path.exists():
        _write_asset("default_config.yaml", config_path)
    if not category_path.exists():
        _write_asset("category_rules.yaml", category_path)
    if not market_path.exists():
        _write_asset("market_calendar.yaml", market_path)
    ensure_templates(workdir / "tasks.xlsx", workdir / "stores.xlsx", workdir / "competitors.xlsx")


def _load_runtime(config_path: Path) -> tuple[Path, object, SQLiteRepository, object]:
    config = load_config(config_path)
    rules = load_rules(config.resolved_workspace_root / "category_rules.yaml", config.resolved_workspace_root / "market_calendar.yaml")
    repo = SQLiteRepository(config.resolved_database_path)
    pipeline = TaskPipeline(config, repo, rules, console=console)
    return config.resolved_workspace_root, config, repo, pipeline


@app.command()
def init_workspace(workdir: Path = typer.Option(Path("."), "--workdir", help="Workspace root to initialize")) -> None:
    """Create config, YAML rules, folders, and Excel input templates."""
    _bootstrap_workspace(workdir.resolve())
    console.print(f"Workspace initialized at [bold]{workdir.resolve()}[/bold]")


@app.command()
def sync_inputs(
    config_path: Path = typer.Option(Path("config.yaml"), "--config", help="Path to config.yaml"),
    tasks_path: Path = typer.Option(Path("tasks.xlsx"), "--tasks", help="Path to tasks.xlsx"),
    stores_path: Path = typer.Option(Path("stores.xlsx"), "--stores", help="Path to stores.xlsx"),
    competitors_path: Path = typer.Option(Path("competitors.xlsx"), "--competitors", help="Path to competitors.xlsx"),
) -> None:
    """Import Excel inputs into SQLite."""
    workspace_root, config, repo, _ = _load_runtime(config_path.resolve())
    try:
        tasks = load_tasks((workspace_root / tasks_path).resolve() if not tasks_path.is_absolute() else tasks_path)
        stores = load_stores((workspace_root / stores_path).resolve() if not stores_path.is_absolute() else stores_path)
        competitors = load_competitors((workspace_root / competitors_path).resolve() if not competitors_path.is_absolute() else competitors_path)
        repo.upsert_tasks(tasks)
        repo.upsert_stores(stores)
        repo.replace_competitors(competitors)
        console.print(f"Imported {len(tasks)} tasks, {len(stores)} stores, {len(competitors)} competitors.")
    finally:
        repo.close()


@app.command()
def list_tasks(config_path: Path = typer.Option(Path("config.yaml"), "--config", help="Path to config.yaml")) -> None:
    """Show imported tasks and pipeline status."""
    _, _, repo, _ = _load_runtime(config_path.resolve())
    try:
        table = Table(title="TEMU TOD Tasks")
        table.add_column("Task ID")
        table.add_column("Status")
        table.add_column("Stage")
        table.add_column("Manifest")
        table.add_column("Updated At")
        for summary in repo.list_tasks():
            table.add_row(
                summary.task_id,
                summary.status,
                summary.current_stage,
                str(summary.manifest_path or ""),
                summary.updated_at.isoformat(timespec="seconds"),
            )
        console.print(table)
    finally:
        repo.close()


@app.command()
def run_task(
    task_id: str = typer.Argument(..., help="Task ID from tasks.xlsx"),
    config_path: Path = typer.Option(Path("config.yaml"), "--config", help="Path to config.yaml"),
    auto_approve: bool = typer.Option(False, "--auto-approve", help="Auto-select top keywords"),
    live: bool = typer.Option(False, "--live", help="Use live browser automation instead of dry-run placeholders"),
) -> None:
    """Run the full semiautomatic pipeline for a task."""
    _, _, repo, pipeline = _load_runtime(config_path.resolve())
    try:
        manifest_path = pipeline.run_task(task_id, auto_approve=auto_approve, live=live)
        console.print(f"Task [bold]{task_id}[/bold] completed. Manifest: {manifest_path}")
    finally:
        repo.close()


@app.command()
def seasonal_plan(
    market: str = typer.Option(..., "--market", help="Market key or alias, for example us or eu"),
    category: str = typer.Option(..., "--category", help="Category key or alias, for example scarf or 方巾"),
    config_path: Path = typer.Option(Path("config.yaml"), "--config", help="Path to config.yaml"),
) -> None:
    """Generate upcoming seasonal windows for a market and category."""
    _, config, repo, _ = _load_runtime(config_path.resolve())
    try:
        rules = load_rules(config.resolved_workspace_root / "category_rules.yaml", config.resolved_workspace_root / "market_calendar.yaml")
        planner = SeasonalPlanner()
        plan = planner.build_market_plan(rules.resolve_market(market), rules.resolve_category(category))
        console.print_json(json.dumps(plan, ensure_ascii=False))
    finally:
        repo.close()


@app.command()
def show_manifest(
    task_id: str = typer.Argument(..., help="Task ID to inspect"),
    config_path: Path = typer.Option(Path("config.yaml"), "--config", help="Path to config.yaml"),
) -> None:
    """Print the manifest JSON for a completed task."""
    _, config, repo, _ = _load_runtime(config_path.resolve())
    try:
        summary = next((item for item in repo.list_tasks() if item.task_id == task_id), None)
        if summary is None or summary.manifest_path is None:
            raise typer.BadParameter(f"No manifest found for task {task_id}. Run sync-inputs and run-task first.")
        manifest_path = summary.manifest_path
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        console.print_json(json.dumps(data, ensure_ascii=False))
    finally:
        repo.close()


def main() -> None:
    app()


@app.command()
def ui(
    config_path: Path = typer.Option(Path("config.yaml"), "--config", help="Path to config.yaml"),
    host: str = typer.Option("127.0.0.1", "--host", help="Host interface for the local UI server"),
    port: int = typer.Option(8765, "--port", help="Port for the local UI server"),
    open_browser: bool = typer.Option(True, "--open-browser/--no-open-browser", help="Open the UI in your browser after startup"),
) -> None:
    """Start the local web console."""
    resolved_config = config_path.resolve()
    application = create_app(resolved_config)
    if open_browser:
        url = f"http://{host}:{port}/"

        def _launch_browser() -> None:
            webbrowser.open(url)

        timer = threading.Timer(1.0, _launch_browser)
        timer.daemon = True
        timer.start()
    uvicorn.run(application, host=host, port=port)


if __name__ == "__main__":
    main()
