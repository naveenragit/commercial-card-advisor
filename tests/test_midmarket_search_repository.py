from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    CommercialCardNeeds,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.search_repository import (
    ProductSearchRepository,
    build_product_filter,
    build_search_text,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.seed.specification import (
    EMBEDDING_DIMENSIONS,
    build_search_documents,
)


class AsyncResults:
    def __init__(self, values: list[dict]) -> None:
        self._values = iter(values)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._values)
        except StopIteration as exc:
            raise StopAsyncIteration from exc


class RecordingSearchClient:
    def __init__(self, results: list[dict], document: dict | None = None) -> None:
        self.results = results
        self.document = document
        self.calls: list[dict] = []

    async def search(self, search_text: str | None = None, **kwargs):
        self.calls.append({"search_text": search_text, **kwargs})
        return AsyncResults(self.results)

    async def get_document(self, *, key: str, selected_fields: list[str]):
        self.calls.append({"key": key, "selected_fields": selected_fields})
        assert self.document is not None
        return self.document


class FakeEmbeddings:
    def __init__(self) -> None:
        self.inputs: list[list[str]] = []

    async def embed(self, texts: list[str]):
        self.inputs.append(list(texts))
        return [[0.0] * EMBEDDING_DIMENSIONS]


def _needs() -> CommercialCardNeeds:
    return CommercialCardNeeds(
        primary_goals=["procurement", "controls"],
        spend_categories=["procurement"],
        required_controls=["vendor allowlist"],
        required_integrations=["erp export"],
        evidence=[
            {
                "turnId": "turn_demo",
                "statement": "PRIVATE TRANSCRIPT SHOULD NEVER ENTER SEARCH",
            }
        ],
    )


def test_search_text_uses_structured_needs_and_filter_escapes_literals() -> None:
    needs = _needs()
    text = build_search_text(needs)
    filter_expression = build_product_filter(needs, as_of=date(2026, 7, 11))

    assert "PRIVATE TRANSCRIPT" not in text
    assert text == "procurement controls vendor allowlist erp export"
    assert "active eq true" in filter_expression
    assert "segment eq 'midmarket'" in filter_expression
    assert "controls/any" in filter_expression

    escaped = CommercialCardNeeds(
        primary_goals=["controls"],
        required_controls=["vendor's limit"],
    )
    assert "vendor''s limit" in build_product_filter(escaped, as_of=date(2026, 7, 11))

    cross_border = CommercialCardNeeds(
        primary_goals=["travel"],
        cross_border_spend=True,
        fee_sensitivity="high",
    )
    assert build_search_text(cross_border) == "travel no foreign transaction fee"


@pytest.mark.asyncio
async def test_search_returns_only_typed_model_safe_candidates() -> None:
    dataset = load_curated_dataset()
    vectors = {
        product.product_id: [0.0] * EMBEDDING_DIMENSIONS for product in dataset.products
    }
    raw = build_search_documents(
        dataset,
        embedding_deployment="embedding-test",
        embeddings=vectors,
    )[2]
    raw["@search.score"] = 4.2
    client = RecordingSearchClient([raw])
    embeddings = FakeEmbeddings()
    repository = ProductSearchRepository(client, embeddings)

    candidates = await repository.search(_needs(), as_of=date(2026, 7, 11))

    assert len(candidates) == 1
    assert candidates[0].retrieval_score == 1
    serialized = candidates[0].model_dump(by_alias=True)
    assert "searchText" not in serialized
    assert "searchVector" not in serialized
    assert "@search.score" not in serialized
    assert "PRIVATE TRANSCRIPT" not in embeddings.inputs[0][0]
    assert "searchText" not in client.calls[0]["select"]


@pytest.mark.asyncio
async def test_no_search_results_degrade_to_empty_candidates() -> None:
    repository = ProductSearchRepository(RecordingSearchClient([]), FakeEmbeddings())
    assert await repository.search(_needs(), as_of=date(2026, 7, 11)) == []


@pytest.mark.asyncio
async def test_exact_product_read_is_typed_and_excludes_search_vector() -> None:
    dataset = load_curated_dataset()
    product = dataset.products[0]
    vectors = {item.product_id: [0.0] * EMBEDDING_DIMENSIONS for item in dataset.products}
    raw = build_search_documents(
        dataset,
        embedding_deployment="embedding-test",
        embeddings=vectors,
    )[0]
    client = RecordingSearchClient([], document=raw)
    repository = ProductSearchRepository(client, FakeEmbeddings())

    result = await repository.get_product(
        product.product_id,
        as_of=datetime(2026, 7, 11, tzinfo=timezone.utc),
    )

    assert result == product
    assert "searchVector" not in client.calls[0]["selected_fields"]
    assert "searchText" not in client.calls[0]["selected_fields"]
    assert client.calls[0]["key"] == product.product_id


@pytest.mark.asyncio
async def test_exact_product_read_tolerates_non_retrievable_search_text() -> None:
    # Azure Search omits non-retrievable fields (searchText, searchVector) from
    # get_document responses; get_product must still build a valid product.
    dataset = load_curated_dataset()
    product = dataset.products[0]
    vectors = {item.product_id: [0.0] * EMBEDDING_DIMENSIONS for item in dataset.products}
    raw = build_search_documents(
        dataset,
        embedding_deployment="embedding-test",
        embeddings=vectors,
    )[0]
    raw.pop("searchText", None)
    raw.pop("searchVector", None)
    client = RecordingSearchClient([], document=raw)
    repository = ProductSearchRepository(client, FakeEmbeddings())

    result = await repository.get_product(
        product.product_id,
        as_of=datetime(2026, 7, 11, tzinfo=timezone.utc),
    )

    assert result.product_id == product.product_id
    assert result.search_text  # synthesized placeholder, non-empty