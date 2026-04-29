from __future__ import annotations

import hashlib
import io
import random
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

import httpx
from PIL import Image, ImageDraw

from ..config import AppConfig
from ..models import DownloadedImage

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - optional in tests
    PlaywrightTimeoutError = TimeoutError
    sync_playwright = None


@dataclass(slots=True)
class PreviewResult:
    keyword: str
    preview_url: str
    preview_count: int


class MJCollector:
    def __init__(self, config: AppConfig) -> None:
        self.config = config

    def preview_keyword(self, keyword: str, browser: str = "chrome") -> PreviewResult:
        preview_url = self.config.search_url_template.format(query=quote_plus(keyword))
        if self.config.dry_run:
            return PreviewResult(keyword=keyword, preview_url=preview_url, preview_count=6)
        preview_count = self._collect_preview_count(preview_url, browser)
        return PreviewResult(keyword=keyword, preview_url=preview_url, preview_count=preview_count)

    def collect_images(
        self,
        keyword: str,
        count: int,
        layout: str,
        raw_dir: Path,
        browser: str = "chrome",
    ) -> list[DownloadedImage]:
        raw_dir.mkdir(parents=True, exist_ok=True)
        if self.config.dry_run:
            return self._create_placeholder_batch(keyword, count, layout, raw_dir)
        urls = self._collect_live_image_urls(keyword, browser, count * 3)
        downloads: list[DownloadedImage] = []
        for index, url in enumerate(urls[: count * 2], start=1):
            target = raw_dir / f"{self._safe_name(keyword)}_{index:03d}.png"
            if self._download_image(url, target):
                downloads.append(DownloadedImage(keyword=keyword, source_url=url, local_path=target, layout=layout))
            if len(downloads) >= count:
                break
        return downloads

    def _collect_preview_count(self, preview_url: str, browser: str) -> int:
        image_urls = self._browse_for_images(preview_url, browser, limit=40)
        return len(image_urls)

    def _collect_live_image_urls(self, keyword: str, browser: str, limit: int) -> list[str]:
        preview_url = self.config.search_url_template.format(query=quote_plus(keyword))
        return self._browse_for_images(preview_url, browser, limit=limit)

    def _browse_for_images(self, url: str, browser: str, limit: int) -> list[str]:
        if sync_playwright is None:
            raise RuntimeError("playwright is not installed. Run pip install -e .")
        channel = "msedge" if browser.lower() == "edge" else "chrome"
        profile = self.config.edge_profile_path if channel == "msedge" else self.config.chrome_profile_path
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                user_data_dir=str(profile),
                channel=channel,
                headless=False,
                timeout=self.config.browser_timeout_ms,
            )
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(url, wait_until="domcontentloaded")
                try:
                    page.locator(self.config.mj_images_tab_selector).first.click(timeout=5000)
                except PlaywrightTimeoutError:
                    pass
                try:
                    page.locator(self.config.mj_results_wait_selector).first.wait_for(timeout=self.config.browser_timeout_ms)
                except PlaywrightTimeoutError:
                    pass
                sources = page.locator(self.config.mj_image_selector).evaluate_all(
                    """
                    (elements) => elements
                      .map((element) => element.currentSrc || element.src || element.getAttribute('src') || '')
                      .filter(Boolean)
                    """
                )
                cleaned = []
                for source in sources:
                    if isinstance(source, str) and source.startswith("http") and source not in cleaned:
                        cleaned.append(source)
                    if len(cleaned) >= limit:
                        break
                return cleaned
            finally:
                context.close()

    def _download_image(self, url: str, target: Path) -> bool:
        response = httpx.get(url, timeout=30.0)
        if response.status_code != 200:
            return False
        target.write_bytes(response.content)
        return True

    def _create_placeholder_batch(self, keyword: str, count: int, layout: str, raw_dir: Path) -> list[DownloadedImage]:
        downloads: list[DownloadedImage] = []
        for index in range(1, count + 1):
            suffix = hashlib.sha1(f"{keyword}-{index}".encode("utf-8")).hexdigest()[:8]
            path = raw_dir / f"{self._safe_name(keyword)}_{suffix}.png"
            width, height = self._placeholder_size(layout, index)
            self._draw_placeholder(path, keyword, width, height)
            downloads.append(
                DownloadedImage(
                    keyword=keyword,
                    source_url=f"dry-run://{keyword}/{index}",
                    local_path=path,
                    width=width,
                    height=height,
                    layout=layout,
                )
            )
        return downloads

    def _draw_placeholder(self, path: Path, keyword: str, width: int, height: int) -> None:
        palette = [
            (233, 182, 98),
            (140, 176, 144),
            (100, 144, 196),
            (190, 118, 118),
        ]
        color = random.choice(palette)
        image = Image.new("RGB", (width, height), color)
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 20, width - 20, height - 20), outline=(255, 255, 255), width=6)
        draw.text((40, 40), keyword[:40], fill=(255, 255, 255))
        image.save(path)

    def _placeholder_size(self, layout: str, index: int) -> tuple[int, int]:
        normalized = layout.lower()
        if normalized == "square":
            return 1024, 1024
        if normalized == "wide":
            return 1200, 800
        if normalized == "tall":
            return 800, 1200
        sizes = [(1024, 1024), (1200, 800), (800, 1200)]
        return sizes[(index - 1) % len(sizes)]

    def _safe_name(self, value: str) -> str:
        cleaned = "".join(char if char.isalnum() else "_" for char in value.lower())
        return cleaned.strip("_") or "keyword"
