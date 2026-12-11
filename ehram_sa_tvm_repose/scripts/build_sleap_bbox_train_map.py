"""Build labeled-data image → SLEAP xywh map (OEM env) for MR train.

Uses the same fixed-square policy as ``export_sleap_bboxes.py`` (default).

    uv run python ehram_sa_tvm_repose/scripts/build_sleap_bbox_train_map.py --fixed-side 130
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

from maze.pipeline.io.sleap_loader import load_slp_file

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_sleap_bboxes import (  # noqa: E402
    _frame_points,
    box_fixed,
    box_hull,
)

_IMG_RE = re.compile(r"img(\d+)\.png$", re.IGNORECASE)


def _bboxes_for_slp(
    slp: Path,
    *,
    score_min: float,
    min_nodes: int,
    min_mean_score: float,
    min_hull_span: float,
    mode: str,
    fixed_side: float,
    pad: float,
    min_side: float,
    width: int = 640,
    height: int = 480,
) -> tuple[np.ndarray, np.ndarray]:
    td = load_slp_file(slp)
    if td is None:
        raise RuntimeError(f"SLEAP load failed: {slp}")
    n = td.n_frames
    bboxes = np.full((n, 4), np.nan, dtype=np.float64)
    valid = np.zeros(n, dtype=bool)
    for fi in range(n):
        xs, ys, mean_sc = _frame_points(td.traces, fi, score_min=score_min)
        if xs.size < min_nodes or mean_sc < min_mean_score:
            continue
        span = max(float(xs.max() - xs.min()), float(ys.max() - ys.min()))
        if span < min_hull_span:
            continue
        if mode == "fixed":
            box = box_fixed(xs, ys, side=fixed_side, width=width, height=height)
        else:
            box = box_hull(xs, ys, pad=pad, min_side=min_side, width=width, height=height)
        if box is None:
            continue
        bboxes[fi] = box
        valid[fi] = True
    return bboxes, valid


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--project",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d"
            r"\ehram_sa_tvm_D-oem-2026-12-09"
        ),
    )
    p.add_argument(
        "--library",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d\smoke_library.json"
        ),
    )
    p.add_argument("--score-min", type=float, default=0.35)
    p.add_argument("--min-nodes", type=int, default=4)
    p.add_argument("--min-mean-score", type=float, default=0.45)
    p.add_argument("--min-hull-span", type=float, default=12.0)
    p.add_argument("--mode", choices=("fixed", "hull"), default="fixed")
    p.add_argument("--fixed-side", type=float, default=130.0)
    p.add_argument("--pad", type=float, default=0.5)
    p.add_argument("--min-side", type=float, default=96.0)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args()

    project = args.project.resolve()
    lib = json.loads(args.library.resolve().read_text(encoding="utf-8"))
    root = Path(lib["root"])
    stem_slp = {
        e["stem"]: root / e["folder"] / f"{e['file_stem']}.h5.slp" for e in lib["videos"]
    }

    mapping: dict[str, list[float]] = {}
    cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for stem_dir in sorted((project / "labeled-data").iterdir()):
        if not stem_dir.is_dir():
            continue
        stem = stem_dir.name
        slp = stem_slp.get(stem)
        if slp is None or not slp.is_file():
            print(f"skip {stem}: no SLP")
            continue
        if stem not in cache:
            cache[stem] = _bboxes_for_slp(
                slp,
                score_min=args.score_min,
                min_nodes=args.min_nodes,
                min_mean_score=args.min_mean_score,
                min_hull_span=args.min_hull_span,
                mode=args.mode,
                fixed_side=args.fixed_side,
                pad=args.pad,
                min_side=args.min_side,
            )
            print(f"{stem}: valid={int(cache[stem][1].sum())}/{len(cache[stem][1])}")
        bboxes, valid = cache[stem]
        for png in stem_dir.glob("img*.png"):
            m = _IMG_RE.search(png.name)
            if not m:
                continue
            fi = int(m.group(1))
            if fi >= len(valid) or not valid[fi]:
                continue
            rel = f"labeled-data/{stem}/{png.name}"
            mapping[rel] = [float(x) for x in bboxes[fi]]

    out = args.out.resolve() if args.out else project / "sleap_bbox_train_map.json"
    out.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    meta = {
        "n": len(mapping),
        "mode": args.mode,
        "fixed_side": args.fixed_side,
        "out": str(out),
    }
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
