from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend.application.fee_credits import (
    FeeCreditContext,
    credit_assessed_fee,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)


class FakeAccounts:
    def __init__(self, account) -> None:
        self.account = account

    async def get_owned_account(self, **_kwargs):
        return self.account


class FakeCredits:
    def __init__(self) -> None:
        self.credit = None

    async def create(self, credit):
        if self.credit is None:
            self.credit = credit
        return self.credit

    async def get_owned(self, **_kwargs):
        return self.credit


@pytest.mark.asyncio
async def test_credit_assessed_fee_updates_only_the_session_effective_account() -> None:
    account = load_curated_dataset().accounts[2]
    fee = account.fee_assessments[0]
    credits = FakeCredits()
    context = FeeCreditContext(
        tenant_id="tenant_demo",
        subject_id="subject_demo",
        session_id="session_demo",
        account_id=account.account_id,
        account_source_tenant_id=account.tenant_id,
        account_source_subject_id=account.subject_id,
    )

    credit, effective, created = await credit_assessed_fee(
        context=context,
        fee_id=fee.fee_id,
        accounts=FakeAccounts(account),
        credits=credits,
        credited_at=datetime(2026, 7, 15, 12, 0, tzinfo=UTC),
    )

    assert created is True
    assert credit.amount.amount == Decimal("85.20")
    assert effective.fee_assessments[0].status == "credited"
    assert effective.aggregate_current_balance.amount == (
        account.aggregate_current_balance.amount - Decimal("85.20")
    )
    assert effective.aggregate_available_credit.amount == (
        account.aggregate_available_credit.amount + Decimal("85.20")
    )
    assert account.fee_assessments[0].status == "posted"

    repeated, repeated_account, repeated_created = await credit_assessed_fee(
        context=context,
        fee_id=fee.fee_id,
        accounts=FakeAccounts(account),
        credits=credits,
        credited_at=datetime(2026, 7, 15, 12, 1, tzinfo=UTC),
    )

    assert repeated == credit
    assert repeated_account == effective
    assert repeated_created is False
