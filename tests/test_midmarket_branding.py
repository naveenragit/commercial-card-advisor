"""Branding contracts for the commercial-card use case."""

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
LEGACY_ISSUER_ASSETS = ROOT / "utils" / "data" / "creditcardsProducts"


def test_legacy_issuer_marketing_assets_are_absent() -> None:
    assert not LEGACY_ISSUER_ASSETS.exists()


def test_midmarket_product_catalog_is_entirely_synthetic() -> None:
    products = json.loads(CATALOG.read_text(encoding="utf-8"))

    assert len(products) == 20
    assert all(product.get("fictional") is True for product in products)