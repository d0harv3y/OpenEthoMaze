"""22-D OFT skeleton features (Sturman ``create_skeleton_v1`` / SA-TVM names).

Thin re-export wrapper around :mod:`maze.pipeline.metrics.sturman_skeleton`
(single source of truth across OEM and ``of_rear_classifier``).
"""

from __future__ import annotations

from maze.pipeline.metrics.sturman_skeleton import (
    N_STURMAN_FEATURES as N_FEATURES,
    STURMAN_FEATURE_NAMES as FEATURE_NAMES,
    angle_between_segments,
    compute_sturman_skeleton_features as skeleton_features,
    polygon_areas,
    segment_lengths,
    zscore_sturman_skeleton as zscore_skeleton,
)

assert N_FEATURES == 22

__all__ = [
    "FEATURE_NAMES",
    "N_FEATURES",
    "segment_lengths",
    "angle_between_segments",
    "polygon_areas",
    "skeleton_features",
    "zscore_skeleton",
]
