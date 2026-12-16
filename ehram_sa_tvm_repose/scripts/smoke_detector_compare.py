"""Compare zero-shot SA-TVM pose: YOLO boxes vs stock FRCNN detector.

DeepLabCut venv::

    .\\DeepLabCut\\.venv\\Scripts\\python.exe `
      ...\\smoke_detector_compare.py --limit 3
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

_REPO = Path(__file__).resolve().parents[2]
_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_SCRIPTS))

from smoke_sleap_bbox_pose import load_contexts, qc_h5, run_pose_only  # noqa: E402


def _spot_chain_pct(h5: Path, floor: float = 0.5) -> float:
    import pandas as pd

    df = pd.read_hdf(h5, key="df_with_missing")
    scorer = df.columns.get_level_values(0)[0]
    ind = df.columns.get_level_values(1)[0]
    parts = ["head_midpoint", "nose", "neck", "mouse_center"]
    cols = [(scorer, ind, p, "likelihood") for p in parts]
    arr = np.column_stack([df[c].to_numpy(float) for c in cols])
    ok = np.any(arr >= floor, axis=1)
    return float(ok.mean())


def run_stock_detector(video: Path, dest: Path) -> Path:
    import deeplabcut

    dest.mkdir(parents=True, exist_ok=True)
    deeplabcut.video_inference_superanimal(
        [str(video)],
        "superanimal_topviewmouse",
        model_name="hrnet_w32",
        detector_name="fasterrcnn_resnet50_fpn_v2",
        max_individuals=1,
        video_adapt=False,
        cropping=None,
        dest_folder=str(dest),
    )
    h5s = sorted(dest.glob("*.h5"))
    if not h5s:
        raise FileNotFoundError(f"no h5 under {dest}")
    return h5s[0]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--data-dir",
        type=Path,
        default=Path(r"C:\Users\d0harv3y\Desktop\ehram\EHRAM_KesnerLab_Vids_for_DOH\Coh4"),
    )
    p.add_argument(
        "--boxes-root",
        type=Path,
        default=_REPO / "ehram_sa_tvm_repose" / "out" / "batch_pose_kesner_mouse",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=_REPO / "ehram_sa_tvm_repose" / "out" / "detector_compare_smoke",
    )
    p.add_argument(
        "--stems",
        nargs="*",
        default=[
            r"SD\videoFLIR_2026-06-02T17_12_15_C_trial2",
            r"SD\videoFLIR_2026-06-02T16_15_43_C_trial1",
            r"Training 1\videoFLIR_2026-05-31T16_34_06_G_trial1",
            r"Recovery\videoFLIR_2026-06-03T16_32_36_G_trial1",
        ],
        help="Relative stem dirs under boxes-root (session\\video_stem)",
    )
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--batch-size", type=int, default=8)
    p.add_argument("--fixed-side-note", type=float, default=290.0)
    p.add_argument(
        "--labeled",
        action="store_true",
        help="Also write labeled overlay videos (slower)",
    )
    args = p.parse_args()

    from deeplabcut.pose_estimation_pytorch.modelzoo.utils import (
        get_super_animal_snapshot_path,
    )

    stock_pose = Path(
        get_super_animal_snapshot_path(
            dataset="superanimal_topviewmouse",
            model_name="hrnet_w32",
        )
    )
    stems = list(args.stems)
    if args.limit > 0:
        stems = stems[: args.limit]

    summary: list[dict] = []
    args.out.mkdir(parents=True, exist_ok=True)

    for rel in stems:
        rel_path = Path(rel)
        stem = rel_path.name
        session = rel_path.parent.as_posix()
        video = args.data_dir / rel_path.parent / f"{stem}.mp4"
        boxes = args.boxes_root / rel_path / "bboxes.npz"
        if not video.is_file():
            print(f"skip missing video {video}", flush=True)
            continue
        if not boxes.is_file():
            print(f"skip missing boxes {boxes}", flush=True)
            continue

        dest = args.out / session / stem
        print(f"\n=== {session}/{stem} ===", flush=True)
        row: dict = {
            "session": session,
            "stem": stem,
            "video": str(video),
            "bboxes": str(boxes),
            "fixed_side": args.fixed_side_note,
        }

        # Arm A: YOLO boxes + zero-shot pose
        contexts, bbox_stats = load_contexts(boxes, carry_forward=True, min_side=64.0)
        t0 = time.perf_counter()
        h5_yolo = run_pose_only(
            video=video,
            contexts=contexts,
            dest=dest / "yolo_boxes_stock_pose",
            pose_checkpoint=stock_pose,
            tag="yolo_stock",
            batch_size=args.batch_size,
            labeled=args.labeled,
            dotsize=2,
        )
        dt_yolo = time.perf_counter() - t0
        qc_h5(h5_yolo, "yolo_boxes+stock_pose")
        spot_yolo = _spot_chain_pct(h5_yolo)
        row["yolo"] = {
            "h5": str(h5_yolo),
            "seconds": round(dt_yolo, 2),
            "spot_chain_0.5": round(spot_yolo, 4),
            "bbox_stats": bbox_stats,
        }

        # Arm B: stock FRCNN + zero-shot pose
        t1 = time.perf_counter()
        h5_stock = run_stock_detector(video, dest / "stock_detector_stock_pose")
        dt_stock = time.perf_counter() - t1
        qc_h5(h5_stock, "stock_detector+stock_pose")
        spot_stock = _spot_chain_pct(h5_stock)
        row["stock"] = {
            "h5": str(h5_stock),
            "seconds": round(dt_stock, 2),
            "spot_chain_0.5": round(spot_stock, 4),
        }
        summary.append(row)
        print(
            f"COMPARE {stem}: yolo_spot={spot_yolo:.3f} ({dt_yolo:.1f}s) "
            f"stock_spot={spot_stock:.3f} ({dt_stock:.1f}s)",
            flush=True,
        )

    out_json = args.out / "compare_summary.json"
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nsummary → {out_json}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
