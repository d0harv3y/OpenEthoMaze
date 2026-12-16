from __future__ import annotations

from typing import Mapping, Sequence

STANDARD_NODE_NAMES: tuple[str, ...] = (
    "nose",
    "tail",
    "neck",
    "hindL",
    "foreL",
    "foreR",
    "hindR",
    "spine",
)

# Full canonical SuperAnimal-TopViewMouse (SA-TVM) 27-keypoint schema.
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

# Sturman DLCAnalyzer OFT part names -> SA-TVM bodyparts (13 parts for 22-D skeleton).
STURMAN_TO_SA_TVM: Mapping[str, str] = {
    "nose": "nose",
    "headcentre": "head_midpoint",
    "neck": "neck",
    "bodycentre": "mouse_center",
    "bcl": "left_midside",
    "bcr": "right_midside",
    "hipl": "left_hip",
    "hipr": "right_hip",
    "earl": "left_ear",
    "earr": "right_ear",
    "tailbase": "tail_base",
    "tailcentre": "tail2",
    "tailtip": "tail_end",
}

# Ordered 13 SA-TVM bodyparts required for Sturman's 22-D skeleton feature table
# (S1-S10 lengths, A1-A6 angles, Ar1-Ar4 polygon areas, P1-P2 arena flags).
STURMAN_SA_TVM_BODYPARTS: tuple[str, ...] = (
    "nose",
    "head_midpoint",
    "neck",
    "mouse_center",
    "left_midside",
    "right_midside",
    "left_hip",
    "right_hip",
    "left_ear",
    "right_ear",
    "tail_base",
    "tail2",
    "tail_end",
)

# Sturman create_skeleton_v1 length segments (S1-S10) + ear spokes.
STURMAN_SA_TVM_EDGES: tuple[tuple[str, str], ...] = (
    ("nose", "head_midpoint"),  # S1
    ("head_midpoint", "neck"),  # S2
    ("neck", "mouse_center"),  # S3
    ("mouse_center", "right_midside"),  # S4
    ("mouse_center", "left_midside"),  # S5
    ("mouse_center", "tail_base"),  # S6
    ("tail_base", "right_hip"),  # S7
    ("tail_base", "left_hip"),  # S8
    ("tail_base", "tail2"),  # S9
    ("tail2", "tail_end"),  # S10
    ("nose", "left_ear"),
    ("nose", "right_ear"),
)

# Named presets accepted by kpMS CLI `--use-bodyparts <preset|csv>`.
BODYPART_PRESETS: Mapping[str, tuple[str, ...]] = {
    "sturman13": STURMAN_SA_TVM_BODYPARTS,
    "sturman": STURMAN_SA_TVM_BODYPARTS,
    "sa_tvm27": SA_TVM_BODYPARTS,
    "standard": STANDARD_NODE_NAMES,
}

# Backup blob polygon (H5 tracking/blob, E6 stream B). Fixed at 8 to match len(STANDARD_NODE_NAMES).
BLOB_VERTEX_COUNT: int = len(STANDARD_NODE_NAMES)
BLOB_NODE_NAMES: tuple[str, ...] = tuple(f"blob_p{i}" for i in range(BLOB_VERTEX_COUNT))

FALLBACK_NODE_INDEX: dict[str, int] = {node_name: index for index, node_name in enumerate(STANDARD_NODE_NAMES)}

SPOT_NODE_NAMES: tuple[str, ...] = ("nose", "neck", "foreL", "foreR")
SPOT_NODE_NAMES_CASEFOLDED: frozenset[str] = frozenset(node_name.casefold() for node_name in SPOT_NODE_NAMES)

SKELETON_EDGES: tuple[tuple[str, str], ...] = (
    ("nose", "neck"),
    ("neck", "spine"),
    ("spine", "tail"),
    ("tail", "hindL"),
    ("tail", "hindR"),
    ("neck", "foreL"),
    ("neck", "foreR"),
)


def resolve_bodypart_selection(
    spec: str | Sequence[str] | None,
) -> tuple[str, ...] | None:
    """Resolve a preset name (e.g. ``sturman13``) or comma-separated bodypart list.

    Returns ``None`` for empty / ``"all"`` (use all bodyparts stored in H5).
    """
    if spec is None:
        return None
    if isinstance(spec, str):
        raw = spec.strip()
        if not raw or raw.casefold() == "all":
            return None
        preset = BODYPART_PRESETS.get(raw.casefold())
        if preset is not None:
            return preset
        parts = tuple(p.strip() for p in raw.split(",") if p.strip())
        return parts or None
    parts = tuple(str(p).strip() for p in spec if str(p).strip())
    if len(parts) == 1:
        single = parts[0].casefold()
        if single == "all":
            return None
        if single in BODYPART_PRESETS:
            return BODYPART_PRESETS[single]
    return parts or None


def is_spot_node_name(node_name: str) -> bool:
    """Return True when a node contributes to the front-body spot."""
    return node_name.strip().casefold() in SPOT_NODE_NAMES_CASEFOLDED


def skeleton_edge_indices(
    node_names: tuple[str, ...] | list[str] = STANDARD_NODE_NAMES,
) -> list[tuple[int, int]]:
    """Convert named skeleton edges to index pairs for a node ordering."""
    name_to_idx = {name: i for i, name in enumerate(node_names)}
    edges = SKELETON_EDGES
    if "mouse_center" in name_to_idx or "head_midpoint" in name_to_idx:
        edges = STURMAN_SA_TVM_EDGES
    return [(name_to_idx[start], name_to_idx[end]) for start, end in edges if start in name_to_idx and end in name_to_idx]
