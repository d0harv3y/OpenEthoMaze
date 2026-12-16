"""Sturman OFT part names ↔ SA-TVM (SuperAnimal–TopViewMouse) bodyparts.

Re-exports canonical definitions from :mod:`maze.core.anatomy` (single source of truth).
See INFO_of_rear_classifier.md.
"""

from __future__ import annotations

from maze.core.anatomy import (
    STURMAN_SA_TVM_BODYPARTS as SA_TVM_PARTS,
    STURMAN_TO_SA_TVM,
)

# Optional knobs (defaults match INFO)
DEFAULT_BODY_PART = "mouse_center"
DEFAULT_TAIL_MID_PART = "tail2"

__all__ = [
    "STURMAN_TO_SA_TVM",
    "SA_TVM_PARTS",
    "DEFAULT_BODY_PART",
    "DEFAULT_TAIL_MID_PART",
]
