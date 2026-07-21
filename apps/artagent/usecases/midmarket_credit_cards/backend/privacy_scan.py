"""Fail-closed canary scanning for local telemetry and persistence artifacts."""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

_MAX_FILE_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class CanaryFinding:
    """One prohibited canary occurrence without retaining surrounding content."""

    path: Path
    canary_index: int


def scan_canaries(
    paths: Iterable[Path],
    canaries: Sequence[str],
    *,
    max_file_bytes: int = _MAX_FILE_BYTES,
) -> tuple[CanaryFinding, ...]:
    """Return exact canary matches in bounded UTF-8 text artifacts.

    Args:
        paths: Files or directories containing exported sink artifacts.
        canaries: Unique values that must not appear in any artifact.
        max_file_bytes: Maximum accepted file size; larger files fail closed.

    Returns:
        Stable path/index findings without copying artifact content.

    Raises:
        ValueError: If paths, canaries, or size limits are invalid.
        OSError: If a requested artifact cannot be read safely.
    """
    requested_paths = tuple(paths)
    normalized_canaries = tuple(value for value in canaries if value)
    if not requested_paths:
        raise ValueError("At least one artifact path is required")
    if not normalized_canaries:
        raise ValueError("At least one non-empty canary is required")
    if max_file_bytes <= 0:
        raise ValueError("Maximum file size must be positive")

    files: list[Path] = []
    for requested in requested_paths:
        if not requested.exists():
            raise ValueError(f"Artifact path does not exist: {requested}")
        if requested.is_file():
            files.append(requested)
        else:
            files.extend(path for path in requested.rglob("*") if path.is_file())

    findings: list[CanaryFinding] = []
    for path in sorted(set(files)):
        size = path.stat().st_size
        if size > max_file_bytes:
            raise OSError(f"Artifact exceeds scan byte limit: {path}")
        raw = path.read_bytes()
        if b"\x00" in raw:
            continue
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for index, canary in enumerate(normalized_canaries):
            if canary in content:
                findings.append(CanaryFinding(path=path, canary_index=index))
    return tuple(findings)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fail when privacy canaries appear in exported text artifacts.",
    )
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--canary", action="append", required=True, dest="canaries")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the artifact scanner without printing canary values or file content."""
    args = _parser().parse_args(argv)
    try:
        findings = scan_canaries(args.paths, args.canaries)
    except (OSError, ValueError) as exc:
        print(f"Privacy scan could not be completed: {exc}")
        return 2
    if findings:
        for finding in findings:
            print(f"Privacy canary found: {finding.path} canary-index={finding.canary_index}")
        return 1
    print(f"Privacy scan passed: artifacts={len(args.paths)} canaries={len(args.canaries)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["CanaryFinding", "main", "scan_canaries"]