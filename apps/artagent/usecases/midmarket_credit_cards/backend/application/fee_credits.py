"""Session-owned synthetic fee credit application logic."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from ..domain.errors import IdempotencyConflictError, ResourceNotFoundError
from ..domain.models import (
    CommercialCardAccountProfile,
    Money,
    SessionFeeCredit,
)


@dataclass(frozen=True, slots=True)
class FeeCreditContext:
    tenant_id: str
    subject_id: str
    session_id: str
    account_id: str
    account_source_tenant_id: str
    account_source_subject_id: str


class AccountReader(Protocol):
    async def get_owned_account(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        account_id: str,
    ) -> CommercialCardAccountProfile: ...


class FeeCreditStore(Protocol):
    async def create(self, credit: SessionFeeCredit) -> SessionFeeCredit: ...

    async def get_owned(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        account_id: str,
    ) -> SessionFeeCredit | None: ...


def apply_fee_credit(
    account: CommercialCardAccountProfile,
    credit: SessionFeeCredit | None,
) -> CommercialCardAccountProfile:
    """Return the session-effective account without mutating the seeded profile."""
    if credit is None:
        return account
    fee = next((item for item in account.fee_assessments if item.fee_id == credit.fee_id), None)
    if (
        fee is None
        or fee.fee_type != credit.fee_type
        or fee.amount != credit.amount
        or credit.account_id != account.account_id
    ):
        raise ResourceNotFoundError("Fee assessment was not found")
    if fee.status == "credited":
        return account
    if account.aggregate_current_balance.amount < credit.amount.amount:
        raise ValueError("Fee credit exceeds the current account balance")

    credited_fees = [
        item.model_copy(update={"status": "credited"}) if item.fee_id == fee.fee_id else item
        for item in account.fee_assessments
    ]
    current_balance = Money(
        amount=account.aggregate_current_balance.amount - credit.amount.amount,
        currency=account.aggregate_current_balance.currency,
    )
    available_credit = Money(
        amount=account.aggregate_available_credit.amount + credit.amount.amount,
        currency=account.aggregate_available_credit.currency,
    )
    return CommercialCardAccountProfile.model_validate(
        {
            **account.model_dump(),
            "aggregate_current_balance": current_balance,
            "aggregate_available_credit": available_credit,
            "fee_assessments": credited_fees,
            "as_of": max(account.as_of, credit.credited_at),
        }
    )


async def get_effective_account(
    *,
    context: FeeCreditContext,
    accounts: AccountReader,
    credits: FeeCreditStore,
) -> CommercialCardAccountProfile:
    """Load the seeded account and apply this session's optional synthetic credit."""
    account = await accounts.get_owned_account(
        tenant_id=context.account_source_tenant_id,
        subject_id=context.account_source_subject_id,
        account_id=context.account_id,
    )
    credit = await credits.get_owned(
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        session_id=context.session_id,
        account_id=context.account_id,
    )
    return apply_fee_credit(account, credit)


async def credit_assessed_fee(
    *,
    context: FeeCreditContext,
    fee_id: str,
    accounts: AccountReader,
    credits: FeeCreditStore,
    credited_at: datetime,
) -> tuple[SessionFeeCredit, CommercialCardAccountProfile, bool]:
    """Credit one posted fee, idempotently, for the current synthetic session."""
    existing = await credits.get_owned(
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        session_id=context.session_id,
        account_id=context.account_id,
    )
    if existing is not None:
        if existing.fee_id != fee_id:
            raise IdempotencyConflictError("This demo session already credited another fee")
        return (
            existing,
            await get_effective_account(
                context=context,
                accounts=accounts,
                credits=credits,
            ),
            False,
        )

    account = await accounts.get_owned_account(
        tenant_id=context.account_source_tenant_id,
        subject_id=context.account_source_subject_id,
        account_id=context.account_id,
    )
    fee = next((item for item in account.fee_assessments if item.fee_id == fee_id), None)
    if fee is None:
        raise ResourceNotFoundError("Fee assessment was not found")
    if fee.status != "posted":
        raise IdempotencyConflictError("Fee assessment is not eligible for another credit")

    requested = SessionFeeCredit(
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        session_id=context.session_id,
        account_id=context.account_id,
        fee_id=fee.fee_id,
        fee_type=fee.fee_type,
        amount=fee.amount,
        credited_at=credited_at,
    )
    stored = await credits.create(requested)
    if stored.fee_id != requested.fee_id:
        raise IdempotencyConflictError("This demo session already credited another fee")
    return stored, apply_fee_credit(account, stored), stored == requested


__all__ = [
    "FeeCreditContext",
    "apply_fee_credit",
    "credit_assessed_fee",
    "get_effective_account",
]
