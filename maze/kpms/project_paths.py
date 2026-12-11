"""kpMS project directory layout (pose-only product)."""

from __future__ import annotations

from pathlib import Path

from .heading_idxs import POSE_STREAM_CHOICES, PoseStream, normalize_pose_stream

# Re-export for callers that imported choices from here.
__all__ = [
    "POSE_STREAM_CHOICES",
    "default_kpms_root",
    "resolve_kpms_project_dir",
]


def default_kpms_root(output_dir: Path | str) -> Path:
    """Return ``<output_dir>/kpms`` (parent of per-product project dirs)."""
    return Path(output_dir) / "kpms"


def resolve_kpms_project_dir(project_dir: Path | str, pose_stream: PoseStream | str = "pose") -> Path:
    """
    Resolve the kpMS project directory for the pose product.

    Layout: ``<kpms_root>/pose/`` (model outputs in ``<kpms_root>/pose/<model_name>/``).
    Legacy ``anatomical`` stream name still resolves to ``pose/``.
    If ``project_dir`` already ends with ``pose`` or ``anatomical``, it is returned as-is
    (``anatomical`` leaf is kept for reading old trees).
    """
    stream = normalize_pose_stream(pose_stream)
    root = Path(project_dir)
    if root.name in ("pose", "anatomical", "blob", "fused"):
        return root
    # New writes always under pose/
    leaf = "pose" if stream in ("pose", "anatomical") else stream
    return root / leaf
