"""Repository-level contracts for synthetic branding and media assets."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CATALOG = (
    ROOT
    / "apps"
    / "artagent"
    / "usecases"
    / "midmarket_credit_cards"
    / "data"
    / "products.json"
)
MEDIA_SUFFIXES = {".gif", ".ico", ".jpeg", ".jpg", ".pdf", ".png", ".svg", ".webp"}
IGNORED_PARTS = {
    ".git",
    ".terraform",
    ".venv",
    "dist",
    "node_modules",
    "playwright-report",
    "test-results",
}


def test_repository_contains_no_unreviewed_media_assets() -> None:
    """Keep company logos and issuer marketing documents out of the repository."""
    assets = sorted(
        path.relative_to(ROOT).as_posix()
        for path in ROOT.rglob("*")
        if path.is_file()
        and path.suffix.lower() in MEDIA_SUFFIXES
        and not IGNORED_PARTS.intersection(path.relative_to(ROOT).parts)
    )

    assert assets == []


def test_commercial_product_catalog_is_entirely_synthetic() -> None:
    products = json.loads(CATALOG.read_text(encoding="utf-8"))

    assert len(products) == 20
    assert all(product.get("fictional") is True for product in products)