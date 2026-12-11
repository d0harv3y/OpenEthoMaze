"""SA-TVM bodypart order + EHRAM 8→SA alias (ladder C/D scripts)."""

from __future__ import annotations

SA_TVM_BODYPARTS: tuple[str, ...] = (
    "nose",
    "left_ear",
    "right_ear",
    "left_ear_tip",
    "right_ear_tip",
    "left_eye",
    "right_eye",
    "neck",
    "mid_back",
    "mouse_center",
    "mid_backend",
    "mid_backend2",
    "mid_backend3",
    "tail_base",
    "tail1",
    "tail2",
    "tail3",
    "tail4",
    "tail5",
    "left_shoulder",
    "left_midside",
    "left_hip",
    "right_shoulder",
    "right_midside",
    "right_hip",
    "tail_end",
    "head_midpoint",
)

# Legacy STANDARD_NODE_NAMES → SA-TVM primary (wayfinder ticket 01)
LEGACY_TO_SA: dict[str, str] = {
    "nose": "nose",
    "neck": "neck",
    "spine": "mouse_center",
    "tail": "tail_base",
    "foreL": "left_shoulder",
    "foreR": "right_shoulder",
    "hindL": "left_hip",
    "hindR": "right_hip",
}

SA_FROM_SLEAP: frozenset[str] = frozenset(LEGACY_TO_SA.values())
