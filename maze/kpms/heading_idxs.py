"""Anterior/posterior keypoint indices for kpMS fit and apply."""

from __future__ import annotations

from typing import Literal

PoseStream = Literal["pose", "anatomical"]

# Public product is pose-only; ``anatomical`` is a one-release compat alias for ``pose``.
POSE_STREAM_CHOICES: tuple[PoseStream, ...] = ("pose", "anatomical")


def normalize_pose_stream(pose_stream: str) -> Literal["pose"]:
    """Map legacy stream names onto the single ``pose`` product."""
    key = str(pose_stream).strip().lower()
    if key in ("", "pose", "anatomical"):
        return "pose"
    if key in ("blob", "fused"):
        raise ValueError(
            f"pose_stream={pose_stream!r} is removed; kpMS is pose-only "
            "(use tracking/pose; blob remains H5 fallback storage only)"
        )
    raise ValueError(f"unknown pose_stream={pose_stream!r}; expected 'pose' (or legacy 'anatomical')")


def anterior_posterior_idxs(
    bodyparts: list[str] | tuple[str, ...],
    pose_stream: PoseStream | str = "pose",
) -> tuple[list[int], list[int]]:
    """
    Return ``(anterior_idxs, posterior_idxs)`` for keypoint-MoSeq heading alignment.

    SA-TVM / pose: ``nose`` → ``tail_base`` (fallback ``tail``).
    """
    _ = normalize_pose_stream(pose_stream)
    bp = list(bodyparts)

    def _idx(name: str, fallback: int) -> int:
        try:
            return bp.index(name)
        except ValueError:
            return fallback

    anterior = [_idx("nose", 0)]
    if "tail_base" in bp:
        posterior = [bp.index("tail_base")]
    elif "tail" in bp:
        posterior = [bp.index("tail")]
    else:
        posterior = [1 if len(bp) > 1 else 0]
    return anterior, posterior
