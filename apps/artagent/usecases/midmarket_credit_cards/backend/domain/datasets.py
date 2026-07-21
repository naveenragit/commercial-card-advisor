"""Load and validate curated synthetic data before seeding or runtime use."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .models import CommercialCardAccountProfile, CommercialCardProduct

DATA_ROOT = Path(__file__).resolve().parents[2] / "data"
_PRODUCT_FORBIDDEN_FIELDS = {
    "accountId",
    "companyId",
    "companyName",
    "consentEventId",
    "contact",
    "email",
    "phone",
    "referralId",
    "sessionId",
    "subjectId",
    "tenantId",
    "transcript",
}
_PRODUCTION_MARKERS = {
    "customer export",
    "live customer",
    "prod export",
    "production export",
}
_CONTACT_PATTERN = re.compile(
    r"(?:[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}|"
    r"\+?1?[ .-]?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4})",
    re.IGNORECASE,
)


class DatasetFileManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_type: Literal[
        "commercial_card_account_profile",
        "commercial_card_product",
    ] = Field(alias="recordType")
    record_count: int = Field(alias="recordCount", ge=1)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class DatasetManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = Field(alias="schemaVersion")
    dataset_version: str = Field(alias="datasetVersion", pattern=r"^\d+\.\d+\.\d+$")
    provenance: str = Field(min_length=20, max_length=240)
    environment_allowlist: list[Literal["development", "test", "demo", "poc"]] = Field(
        alias="environmentAllowlist",
        min_length=1,
    )
    files: dict[str, DatasetFileManifest]


@dataclass(frozen=True, slots=True)
class CuratedDataset:
    """Validated source records paired with their committed manifest."""

    manifest: DatasetManifest
    accounts: tuple[CommercialCardAccountProfile, ...]
    products: tuple[CommercialCardProduct, ...]


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Curated dataset file is invalid: {path.name}") from exc


def _verify_hash(path: Path, expected_sha256: str) -> None:
    try:
        content = path.read_bytes().replace(b"\r\n", b"\n")
        actual = hashlib.sha256(content).hexdigest()
    except OSError as exc:
        raise ValueError(f"Curated dataset file is unavailable: {path.name}") from exc
    if actual != expected_sha256:
        raise ValueError(f"Curated dataset hash mismatch: {path.name}")


def _scan_source(value: Any, *, product_source: bool = False) -> None:
    if isinstance(value, dict):
        if product_source:
            prohibited = sorted(_PRODUCT_FORBIDDEN_FIELDS & set(value))
            if prohibited:
                raise ValueError(f"Product source contains prohibited fields: {prohibited}")
        for nested in value.values():
            _scan_source(nested, product_source=product_source)
        return
    if isinstance(value, list):
        for nested in value:
            _scan_source(nested, product_source=product_source)
        return
    if isinstance(value, str):
        normalized = value.casefold()
        if any(marker in normalized for marker in _PRODUCTION_MARKERS):
            raise ValueError("Curated data contains a production-export marker")
        if _CONTACT_PATTERN.search(value):
            raise ValueError("Curated data contains a realistic contact marker")


def load_curated_dataset(data_root: Path = DATA_ROOT) -> CuratedDataset:
    """Validate committed hashes, strict records, and cross-dataset references."""
    manifest = DatasetManifest.model_validate(_read_json(data_root / "manifest.json"))
    required_files = {"accounts.json", "products.json"}
    if set(manifest.files) != required_files:
        raise ValueError("Curated dataset manifest has unexpected files")

    raw_by_file: dict[str, Any] = {}
    for file_name in sorted(required_files):
        path = data_root / file_name
        file_manifest = manifest.files[file_name]
        _verify_hash(path, file_manifest.sha256)
        raw = _read_json(path)
        if not isinstance(raw, list) or len(raw) != file_manifest.record_count:
            raise ValueError(f"Curated dataset count mismatch: {file_name}")
        _scan_source(raw, product_source=file_name == "products.json")
        raw_by_file[file_name] = raw

    accounts = tuple(
        TypeAdapter(list[CommercialCardAccountProfile]).validate_python(
            raw_by_file["accounts.json"]
        )
    )
    products = tuple(
        TypeAdapter(list[CommercialCardProduct]).validate_python(raw_by_file["products.json"])
    )

    account_ids = [account.account_id for account in accounts]
    company_ids = [account.company_id for account in accounts]
    product_ids = [product.product_id for product in products]
    for label, identifiers in (
        ("account", account_ids),
        ("company", company_ids),
        ("product", product_ids),
    ):
        if len(identifiers) != len(set(identifiers)):
            raise ValueError(f"Curated dataset contains duplicate {label} IDs")

    catalog_ids = set(product_ids)
    unresolved = sorted(
        {
            product_id
            for account in accounts
            for product_id in account.current_products
            if product_id != "legacy_commercial_card" and product_id not in catalog_ids
        }
    )
    if unresolved:
        raise ValueError(f"Account source references unknown products: {unresolved}")

    return CuratedDataset(manifest=manifest, accounts=accounts, products=products)


__all__ = [
    "CuratedDataset",
    "DATA_ROOT",
    "DatasetManifest",
    "load_curated_dataset",
]