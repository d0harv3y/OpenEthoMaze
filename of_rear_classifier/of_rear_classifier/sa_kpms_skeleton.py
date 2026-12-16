"""SA-TVM keypoint subset for keypoint-MoSeq (kpMS) on open-field SuperAnimal tracks.

Re-exports canonical 13-keypoint Sturman SA-TVM subset and edges from
:mod:`maze.core.anatomy` (single source of truth across OEM and ``of_rear_classifier``).
"""

from __future__ import annotations

from maze.core.anatomy import (
    STURMAN_SA_TVM_BODYPARTS as SA_KPMS_BODY_PARTS,
    STURMAN_SA_TVM_EDGES as SA_KPMS_EDGES,
)

assert len(SA_KPMS_BODY_PARTS) == 13

__all__ = ["SA_KPMS_BODY_PARTS", "SA_KPMS_EDGES"]
