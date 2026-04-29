from __future__ import annotations

from pathlib import Path

from PIL import Image

from ..models import ValidationIssue
from ..rules import CategoryRule, parse_ratio


class ImageValidator:
    def validate_processed_images(self, processed_dir: Path, category_rule: CategoryRule) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        target_ratio = parse_ratio(category_rule.carousel_ratio)
        shipping_ratio = parse_ratio(category_rule.shipping_ratio)
        for path in sorted(processed_dir.glob("*")):
            if not path.is_file():
                continue
            with Image.open(path) as image:
                width, height = image.size
            if width < category_rule.carousel_width or height < category_rule.carousel_min_height:
                issues.append(
                    ValidationIssue(
                        level="warning",
                        message=f"Carousel requirement may fail: need width >= {category_rule.carousel_width} and height >= {category_rule.carousel_min_height}",
                        file_name=path.name,
                    )
                )
            if not self._matches_ratio(width, height, target_ratio):
                issues.append(
                    ValidationIssue(
                        level="warning",
                        message=f"Image ratio differs from carousel target {category_rule.carousel_ratio}",
                        file_name=path.name,
                    )
                )
            if not self._matches_ratio(width, height, shipping_ratio):
                issues.append(
                    ValidationIssue(
                        level="info",
                        message=f"Image ratio differs from shipping target {category_rule.shipping_ratio}",
                        file_name=path.name,
                    )
                )
            size_mb = path.stat().st_size / (1024 * 1024)
            if size_mb > category_rule.carousel_max_size_mb:
                issues.append(
                    ValidationIssue(
                        level="warning",
                        message=f"File size {size_mb:.2f}MB exceeds carousel limit {category_rule.carousel_max_size_mb}MB",
                        file_name=path.name,
                    )
                )
        return issues

    def _matches_ratio(self, width: int, height: int, ratio: tuple[int, int], tolerance: float = 0.08) -> bool:
        expected = ratio[0] / ratio[1]
        actual = width / height
        return abs(actual - expected) <= tolerance
