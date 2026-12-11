"""Seed DLC CollectedData from SLEAP (8) + optional SA SLEAP-bbox H5 (rest).

Writes ``labeled-data/<stem>/CollectedData_<scorer>.h5`` (+ CSV) aligned to
PNGs named ``imgXXXXX.png`` (frame index in the name).

OEM env::

    uv run python ehram_sa_tvm_repose/scripts/seed_dlc_collected_data.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from maze.core.anatomy import STANDARD_NODE_NAMES
from maze.pipeline.io.sleap_loader import load_slp_file

from ehram_sa_tvm_repose.sa_tvm_parts import (
    LEGACY_TO_SA,
    SA_FROM_SLEAP,
    SA_TVM_BODYPARTS,
)


def _sa_h5_pose(h5: Path, frame_idx: int) -> dict[str, tuple[float, float, float]] | None:
    """Return bodypart -> (x, y, lik) for one frame, or None."""
    df = pd.read_hdf(h5)
    if frame_idx < 0 or frame_idx >= len(df):
        return None
    scorer = df.columns.get_level_values(0)[0]
    ind = df.columns.get_level_values(1)[0]
    row: dict[str, tuple[float, float, float]] = {}
    for bp in SA_TVM_BODYPARTS:
        try:
            x = float(df[(scorer, ind, bp, "x")].iloc[frame_idx])
            y = float(df[(scorer, ind, bp, "y")].iloc[frame_idx])
            lik = float(df[(scorer, ind, bp, "likelihood")].iloc[frame_idx])
        except KeyError:
            continue
        row[bp] = (x, y, lik)
    return row


def build_collected(
    *,
    labeled_dir: Path,
    slp: Path,
    sa_h5: Path | None,
    scorer: str,
    sleap_score_min: float,
    sa_lik_min: float,
    synthesize_head_midpoint: bool,
) -> pd.DataFrame:
    td = load_slp_file(slp)
    if td is None:
        raise RuntimeError(f"SLEAP load failed: {slp}")

    pngs = sorted(labeled_dir.glob("img*.png"))
    if not pngs:
        raise FileNotFoundError(f"no img*.png in {labeled_dir}")

    cols = pd.MultiIndex.from_product(
        [[scorer], list(SA_TVM_BODYPARTS), ["x", "y"]],
        names=["scorer", "bodyparts", "coords"],
    )
    rows: list[list[float]] = []
    index: list[str] = []

    for png in pngs:
        # img01234.png
        stem = png.stem
        fi = int(stem.replace("img", ""))
        vals = {bp: (np.nan, np.nan) for bp in SA_TVM_BODYPARTS}

        # SLEAP → 8
        for legacy in STANDARD_NODE_NAMES:
            sa = LEGACY_TO_SA[legacy]
            tr = td.traces[legacy]
            if fi >= td.n_frames or not tr["visible"][fi]:
                continue
            x = float(tr["x"][fi])
            y = float(tr["y"][fi])
            sc = float(tr["score"][fi])
            if np.isnan(x) or np.isnan(y) or sc < sleap_score_min:
                continue
            vals[sa] = (x, y)

        # Optional SA fill for non-SLEAP channels
        if sa_h5 is not None and sa_h5.is_file():
            pose = _sa_h5_pose(sa_h5, fi)
            if pose:
                for bp, (x, y, lik) in pose.items():
                    if bp in SA_FROM_SLEAP:
                        continue
                    if lik < sa_lik_min or np.isnan(x) or np.isnan(y) or x < 0 or y < 0:
                        continue
                    vals[bp] = (x, y)

        if synthesize_head_midpoint:
            nx, ny = vals["nose"]
            kx, ky = vals["neck"]
            hx, hy = vals["head_midpoint"]
            if np.isnan(hx) and not np.isnan(nx) and not np.isnan(kx):
                vals["head_midpoint"] = ((nx + kx) / 2.0, (ny + ky) / 2.0)

        row: list[float] = []
        for bp in SA_TVM_BODYPARTS:
            x, y = vals[bp]
            row.extend([x, y])
        rows.append(row)
        # DLC / napari-deeplabcut expect MultiIndex rows:
        # ('labeled-data', '<video_stem>', 'imgXXXXX.png')
        index.append(("labeled-data", labeled_dir.name, png.name))

    df = pd.DataFrame(
        rows,
        columns=cols,
        index=pd.MultiIndex.from_tuples(index, names=["dir0", "dir1", "filename"]),
    )
    # Unnamed path index after collapse → napari reset_index column is level_0
    df.index = df.index.set_names([None, None, None])
    return df


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--labeled-dir",
        type=Path,
        default=None,
        help="DLC labeled-data/<stem> dir (default: search ladder_d/**/labeled-data/Test1_masked_noholes)",
    )
    p.add_argument(
        "--frames-fallback",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d\frames\Test1_masked_noholes"
        ),
        help="If labeled-dir missing, seed against extracted frames here",
    )
    p.add_argument(
        "--slp",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Desktop\ehram\IMPRESS_ehram_standard format"
            r"\EHRAM Cohort 1 DARPA videos\Test 1.h5.slp"
        ),
    )
    p.add_argument(
        "--sa-h5",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\sleap_bbox\stock"
        ),
        help="Dir containing stock SLEAP-bbox *.h5, or a file path",
    )
    p.add_argument("--scorer", type=str, default="oem")
    p.add_argument("--sleap-score-min", type=float, default=0.35)
    p.add_argument("--sa-lik-min", type=float, default=0.15)
    p.add_argument("--no-synth-head-midpoint", action="store_true")
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Override output dir (default: labeled-dir or frames-fallback)",
    )
    args = p.parse_args()

    ladder_root = Path(r"C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\out\ladder_d")
    if args.labeled_dir is not None:
        labeled = Path(args.labeled_dir)
    else:
        matches = list(ladder_root.glob("**/labeled-data/Test1_masked_noholes"))
        labeled = matches[0] if matches else args.frames_fallback
    labeled = Path(labeled).resolve()
    if not labeled.is_dir():
        labeled = args.frames_fallback.resolve()
    if not labeled.is_dir():
        raise FileNotFoundError(
            f"no labeled/frames dir; run select_label_frames (+ init_dlc_sa_project) first: {labeled}"
        )

    sa_h5: Path | None = Path(args.sa_h5)
    if sa_h5.is_dir():
        found = list(sa_h5.glob("*.h5"))
        sa_h5 = found[0] if found else None
    elif not sa_h5.is_file():
        sa_h5 = None

    out_dir = Path(args.out_dir).resolve() if args.out_dir else labeled
    out_dir.mkdir(parents=True, exist_ok=True)

    df = build_collected(
        labeled_dir=labeled if list(labeled.glob("img*.png")) else args.frames_fallback.resolve(),
        slp=args.slp.resolve(),
        sa_h5=sa_h5,
        scorer=args.scorer,
        sleap_score_min=args.sleap_score_min,
        sa_lik_min=args.sa_lik_min,
        synthesize_head_midpoint=not args.no_synth_head_midpoint,
    )

    # If PNGs live in frames-fallback but out is labeled-dir, ensure names match
    h5_path = out_dir / f"CollectedData_{args.scorer}.h5"
    csv_path = out_dir / f"CollectedData_{args.scorer}.csv"
    df.to_hdf(h5_path, key="df_with_missing", mode="w")
    df.to_csv(csv_path)
    meta = {
        "out_dir": str(out_dir),
        "n_images": len(df),
        "sa_h5": str(sa_h5) if sa_h5 else None,
        "scorer": args.scorer,
        "synth_head_midpoint": not args.no_synth_head_midpoint,
    }
    (out_dir / "seed_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    print(f"wrote {h5_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
