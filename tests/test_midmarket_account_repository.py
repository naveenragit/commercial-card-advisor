from __future__ import annotations

from copy import deepcopy

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.errors import (
    ResourceNotFoundError,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.account_repository import (
    AccountRepository,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.seed.specification import (
    build_account_documents,
)
from bson import BSON
from bson.codec_options import CodecOptions


class RecordingCollection:
    def __init__(self, document: dict | None) -> None:
        self.document = document
        self.filters: list[dict[str, object]] = []

    async def find_one(self, filter: dict[str, object]):
        self.filters.append(deepcopy(filter))
        return deepcopy(self.document)


@pytest.mark.asyncio
async def test_account_lookup_always_uses_complete_owner_tuple() -> None:
    dataset = load_curated_dataset()
    collection = RecordingCollection(build_account_documents(dataset)[0])
    repository = AccountRepository(collection)
    expected = dataset.accounts[0]

    account = await repository.get_owned_account(
        tenant_id=expected.tenant_id,
        subject_id=expected.subject_id,
        account_id=expected.account_id,
    )

    assert account == expected
    assert collection.filters == [
        {
            "tenantId": expected.tenant_id,
            "subjectId": expected.subject_id,
            "accountId": expected.account_id,
        }
    ]


@pytest.mark.asyncio
async def test_account_lookup_accepts_timezone_aware_mongo_round_trip() -> None:
    dataset = load_curated_dataset()
    encoded = BSON.encode(build_account_documents(dataset)[0])
    document = BSON(encoded).decode(codec_options=CodecOptions(tz_aware=True))
    repository = AccountRepository(RecordingCollection(document))

    account = await repository.get_owned_account(
        tenant_id=dataset.accounts[0].tenant_id,
        subject_id=dataset.accounts[0].subject_id,
        account_id=dataset.accounts[0].account_id,
    )

    assert account == dataset.accounts[0]
    assert account.as_of.tzinfo is not None


@pytest.mark.asyncio
async def test_cross_owner_lookup_degrades_to_not_found() -> None:
    collection = RecordingCollection(None)
    repository = AccountRepository(collection)

    with pytest.raises(ResourceNotFoundError, match="not found"):
        await repository.get_owned_account(
            tenant_id="tenant_other",
            subject_id="subject_other",
            account_id="account_demo",
        )
