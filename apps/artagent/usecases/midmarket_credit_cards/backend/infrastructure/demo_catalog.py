"""Safe demo selectors paired with internal synthetic source-owner tuples."""

from __future__ import annotations

from dataclasses import dataclass

from ..domain.datasets import CuratedDataset, load_curated_dataset
from ..domain.errors import ResourceNotFoundError


@dataclass(frozen=True, slots=True)
class DemoCompany:
    """A safe selector with source ownership retained only for repository access."""

    account_id: str
    company_id: str
    company_name: str
    customer_name: str
    customer_role: str
    source_tenant_id: str
    source_subject_id: str


class DemoCompanyCatalog:
    """Resolve only account selectors committed in the validated synthetic dataset."""

    def __init__(self, companies: tuple[DemoCompany, ...]) -> None:
        if not companies:
            raise ValueError("At least one demo company is required")
        self._by_account = {company.account_id: company for company in companies}
        if len(self._by_account) != len(companies):
            raise ValueError("Demo account selectors must be unique")

    @classmethod
    def from_dataset(cls, dataset: CuratedDataset) -> DemoCompanyCatalog:
        return cls(
            tuple(
                DemoCompany(
                    account_id=account.account_id,
                    company_id=account.company_id,
                    company_name=account.company_name,
                    customer_name=account.customer.full_name,
                    customer_role=account.customer.role,
                    source_tenant_id=account.tenant_id,
                    source_subject_id=account.subject_id,
                )
                for account in dataset.accounts
            )
        )

    @classmethod
    def load(cls) -> DemoCompanyCatalog:
        """Load and hash-validate the committed synthetic selector source once at startup."""
        return cls.from_dataset(load_curated_dataset())

    def list_safe(self) -> tuple[DemoCompany, ...]:
        """Return selectors in deterministic display order."""
        return tuple(sorted(self._by_account.values(), key=lambda value: value.company_name))

    def resolve(self, account_id: str) -> DemoCompany:
        """Resolve an allowlisted selector without exposing its source owner tuple."""
        company = self._by_account.get(account_id)
        if company is None:
            raise ResourceNotFoundError("Demo company was not found")
        return company


__all__ = ["DemoCompany", "DemoCompanyCatalog"]