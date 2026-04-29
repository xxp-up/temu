from __future__ import annotations

import shutil
from collections import OrderedDict
from pathlib import Path

import imagehash
from PIL import Image, UnidentifiedImageError

from ..models import DedupeResult, DownloadedImage


class DedupeService:
    def dedupe_by_source(self, downloads: list[DownloadedImage]) -> list[DownloadedImage]:
        unique: OrderedDict[str, DownloadedImage] = OrderedDict()
        for item in downloads:
            if item.source_url not in unique:
                unique[item.source_url] = item
        return list(unique.values())

    def dedupe_downloads(self, downloads: list[DownloadedImage], deduped_dir: Path, threshold: int) -> DedupeResult:
        deduped_dir.mkdir(parents=True, exist_ok=True)
        result = DedupeResult()
        seen_hashes: dict[str, tuple[imagehash.ImageHash, DownloadedImage]] = {}
        for item in self.dedupe_by_source(downloads):
            try:
                with Image.open(item.local_path) as image:
                    hashed = imagehash.phash(image)
                    item.width, item.height = image.size
            except (FileNotFoundError, UnidentifiedImageError):
                result.duplicates.append(item)
                continue
            duplicate_key = None
            for key, (existing_hash, existing_item) in seen_hashes.items():
                if abs(hashed - existing_hash) <= threshold:
                    duplicate_key = key
                    item.duplicate_of = existing_item.local_path.name
                    break
            if duplicate_key is not None:
                result.duplicates.append(item)
                continue
            target = deduped_dir / item.local_path.name
            if item.local_path != target:
                shutil.copy2(item.local_path, target)
            item.local_path = target
            seen_hashes[item.local_path.name] = (hashed, item)
            result.kept.append(item)
        return result

    def materialize_processed_images(self, dedupe_result: DedupeResult, processed_dir: Path) -> list[Path]:
        processed_dir.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for index, item in enumerate(dedupe_result.kept, start=1):
            suffix = item.local_path.suffix.lower() or ".png"
            target = processed_dir / f"{index:03d}{suffix}"
            shutil.copy2(item.local_path, target)
            paths.append(target)
        return paths
