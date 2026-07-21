"""Command-line entry point for dry-run, seed, verify, and cleanup operations."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence

from ..domain.datasets import load_curated_dataset
from .adapters import create_live_seed_resources
from .workflow import (
    SeedError,
    SeedResult,
    cleanup_dataset,
    dry_run,
    seed_dataset,
    verify_dataset,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Seed the synthetic mid-market commercial-card data-plane assets."
    )
    parser.add_argument("--environment", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--verify-only", action="store_true")
    mode.add_argument("--cleanup", action="store_true")
    parser.add_argument("--confirm-cleanup", action="store_true")
    parser.add_argument("--dataset-version")
    parser.add_argument("--mongo-uri")
    parser.add_argument("--database-name")
    parser.add_argument("--search-endpoint")
    parser.add_argument("--openai-endpoint")
    parser.add_argument("--embedding-deployment")
    parser.add_argument("--managed-identity-client-id")
    parser.add_argument("--retry-attempts", type=int, default=6)
    parser.add_argument("--retry-delay-seconds", type=float, default=5.0)
    return parser


def _summary(result: SeedResult) -> dict[str, object]:
    summary: dict[str, object] = {
        "mode": result.mode,
        "environment": result.plan.environment,
        "datasetVersion": result.plan.dataset_version,
        "accountCount": result.plan.account_count,
        "productCount": result.plan.product_count,
        "accountFingerprint": result.plan.account_fingerprint,
        "productFingerprint": result.plan.product_fingerprint,
    }
    if result.mongo_count is not None:
        summary["verifiedAccountCount"] = result.mongo_count
    if result.search_count is not None:
        summary["verifiedProductCount"] = result.search_count
    if result.hybrid_query_verified is not None:
        summary["hybridQueryVerified"] = result.hybrid_query_verified
    if result.mode == "cleanup":
        summary["deletedAccountCount"] = result.deleted_account_count
        summary["deletedProductCount"] = result.deleted_product_count
    return summary


def _require_live_arguments(
    parser: argparse.ArgumentParser,
    arguments: argparse.Namespace,
) -> None:
    required = {
        "--mongo-uri": arguments.mongo_uri,
        "--database-name": arguments.database_name,
        "--search-endpoint": arguments.search_endpoint,
        "--openai-endpoint": arguments.openai_endpoint,
        "--embedding-deployment": arguments.embedding_deployment,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        parser.error(f"live mode requires: {', '.join(missing)}")
    if arguments.retry_attempts < 1 or arguments.retry_delay_seconds < 0:
        parser.error("retry settings must be nonnegative with at least one attempt")
    if arguments.confirm_cleanup and not arguments.cleanup:
        parser.error("--confirm-cleanup is valid only with --cleanup")
    if arguments.cleanup and not arguments.dataset_version:
        parser.error("--cleanup requires --dataset-version")


async def _run_live(arguments: argparse.Namespace) -> SeedResult:
    dataset = load_curated_dataset()
    resources = create_live_seed_resources(
        mongo_uri=arguments.mongo_uri,
        database_name=arguments.database_name,
        search_endpoint=arguments.search_endpoint,
        openai_endpoint=arguments.openai_endpoint,
        embedding_deployment=arguments.embedding_deployment,
        managed_identity_client_id=arguments.managed_identity_client_id,
    )
    try:
        if arguments.cleanup:
            return await cleanup_dataset(
                environment=arguments.environment,
                dataset=dataset,
                mongo=resources.mongo,
                search=resources.search,
                dataset_version=arguments.dataset_version,
                confirmed=arguments.confirm_cleanup,
            )
        if arguments.verify_only:
            return await verify_dataset(
                environment=arguments.environment,
                dataset=dataset,
                mongo=resources.mongo,
                search=resources.search,
                embeddings=resources.embeddings,
                retry_attempts=arguments.retry_attempts,
                retry_delay_seconds=arguments.retry_delay_seconds,
            )
        return await seed_dataset(
            environment=arguments.environment,
            dataset=dataset,
            mongo=resources.mongo,
            search=resources.search,
            embeddings=resources.embeddings,
            embedding_deployment=arguments.embedding_deployment,
            retry_attempts=arguments.retry_attempts,
            retry_delay_seconds=arguments.retry_delay_seconds,
        )
    finally:
        await resources.close()


def main(argv: Sequence[str] | None = None) -> int:
    """Run one seed mode and print only counts, versions, and fingerprints."""
    parser = _parser()
    arguments = parser.parse_args(argv)
    try:
        if arguments.dry_run:
            result = dry_run(arguments.environment, load_curated_dataset())
        else:
            _require_live_arguments(parser, arguments)
            result = asyncio.run(_run_live(arguments))
    except (SeedError, ValueError, RuntimeError) as exc:
        print(f"Seed operation failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(json.dumps(_summary(result), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())