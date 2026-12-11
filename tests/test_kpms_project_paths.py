"""kpMS pose-only project directory layout."""

from __future__ import annotations

from pathlib import Path

import pytest

from maze.kpms.heading_idxs import normalize_pose_stream
from maze.kpms.project_paths import default_kpms_root, resolve_kpms_project_dir


def test_default_kpms_root() -> None:
    assert default_kpms_root("/data/out") == Path("/data/out/kpms")


def test_resolve_appends_pose_subdir() -> None:
    root = Path("/proj/kpms")
    assert resolve_kpms_project_dir(root, "pose") == Path("/proj/kpms/pose")
    assert resolve_kpms_project_dir(root, "anatomical") == Path("/proj/kpms/pose")


def test_resolve_idempotent_when_already_stream_specific() -> None:
    already = Path("/proj/kpms/pose")
    assert resolve_kpms_project_dir(already, "pose") == already
    legacy = Path("/proj/kpms/anatomical")
    assert resolve_kpms_project_dir(legacy, "pose") == legacy


def test_normalize_rejects_blob_fused() -> None:
    with pytest.raises(ValueError, match="pose-only"):
        normalize_pose_stream("blob")
    with pytest.raises(ValueError, match="pose-only"):
        normalize_pose_stream("fused")
