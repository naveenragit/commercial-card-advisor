from __future__ import annotations

from pathlib import Path

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.privacy_scan import (
    main,
    scan_canaries,
)


def test_privacy_scan_passes_clean_text_and_skips_binary(tmp_path: Path) -> None:
    (tmp_path / "telemetry.json").write_text('{"resultCode":"ok"}', encoding="utf-8")
    (tmp_path / "binary.bin").write_bytes(b"\x00CANARY-PRIVATE")

    assert scan_canaries([tmp_path], ["CANARY-PRIVATE"]) == ()
    assert main([str(tmp_path), "--canary", "CANARY-PRIVATE"]) == 0


def test_privacy_scan_reports_path_and_index_without_echoing_canary(
    tmp_path: Path,
    capsys,
) -> None:
    canary = "CANARY-TRANSCRIPT-ACCOUNT-REFERRAL"
    artifact = tmp_path / "postcall.json"
    artifact.write_text(f'{{"content":"{canary}"}}', encoding="utf-8")

    findings = scan_canaries([tmp_path], [canary])

    assert [(finding.path, finding.canary_index) for finding in findings] == [(artifact, 0)]
    assert main([str(tmp_path), "--canary", canary]) == 1
    output = capsys.readouterr().out
    assert str(artifact) in output
    assert canary not in output


def test_privacy_scan_fails_closed_for_missing_or_oversized_artifacts(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="does not exist"):
        scan_canaries([tmp_path / "missing"], ["CANARY"])

    oversized = tmp_path / "oversized.txt"
    oversized.write_text("clean", encoding="utf-8")
    with pytest.raises(OSError, match="byte limit"):
        scan_canaries([oversized], ["CANARY"], max_file_bytes=1)