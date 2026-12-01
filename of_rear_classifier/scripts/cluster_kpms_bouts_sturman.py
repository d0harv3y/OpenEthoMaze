"""Pilot: kpMS syllable bouts × Sturman S/A/Ar mean+range → HDBSCAN.

Asks whether rearing (Supported/Unsupported) separates as cluster(s) when each
kpMS bout is summarized by Sturman distance/angle/area mean and range on
**per-video z-scored** frame features.

Example (PowerShell)::

    uv sync --extra kpms
    uv run python of_rear_classifier/scripts/cluster_kpms_bouts_sturman.py `
      --kpms-root "D:/Open Field Frailty/Open Field - kpms_sa13_per_video" `
      --h5-dir "D:/Open Field Frailty/Open Field - superanimal" `
      --quad-csv "D:/DeepLabCut/of_frailty/floor_quads/floor_quads.csv" `
      --video-ids "Test 29,Test 68,Test 133,Test 103" `
      --scorer DOH `
      --out-dir of_rear_classifier/runs/kpms_bout_sturman_hdbscan `
      --min-cluster-size 40

Needs ``hdbscan`` (``maze[kpms]``). Lab paths are CLI args only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Repo root on path when launched as script.
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
_PKG = Path(__file__).resolve().parents[1]
if str(_PKG) not in sys.path:
    sys.path.insert(0, str(_PKG))

from of_rear_classifier.bout_sturman_matrix import (  # noqa: E402
    bout_feature_column_names,
    bout_rows_for_video,
    cluster_rear_enrichment,
    discover_video_ids_with_bouts,
    run_hdbscan,
    standardize_bout_matrix,
)
from of_rear_classifier.davis_transfer import (  # noqa: E402
    discover_sa_h5,
    paint_davis_frame_labels,
)
from of_rear_classifier.label_store import default_labels_path, load_labels  # noqa: E402
from of_rear_classifier.sa_features import load_sa_video_features  # noqa: E402
from of_rear_classifier.syllable_bouts import load_bout_table  # noqa: E402


def _parse_ids(raw: str | None) -> list[str] | None:
    if raw is None or not str(raw).strip():
        return None
    return [x.strip() for x in str(raw).split(",") if x.strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kpms-root", type=Path, required=True, help="…/kpms_sa13_per_video")
    p.add_argument("--h5-dir", type=Path, required=True)
    p.add_argument("--quad-csv", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--video-ids", type=str, default=None, help="Comma list; default=all with bouts")
    p.add_argument("--scorer", type=str, default="DOH", help="Human label CSV under model/labels/")
    p.add_argument("--min-bout-frames", type=int, default=5)
    p.add_argument(
        "--min-cluster-size",
        type=int,
        default=10,
        help="HDBSCAN min_cluster_size (raw 40-D bout space is sparse; start ~10–15)",
    )
    p.add_argument(
        "--min-samples",
        type=int,
        default=1,
        help="HDBSCAN min_samples (1 is more permissive than leaving default=mcs)",
    )
    p.add_argument("--max-videos", type=int, default=0, help="Optional cap after discovery (0=all)")
    args = p.parse_args(argv)

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    wanted = _parse_ids(args.video_ids)
    video_ids = discover_video_ids_with_bouts(args.kpms_root, wanted)
    if args.max_videos and args.max_videos > 0:
        video_ids = video_ids[: int(args.max_videos)]
    if not video_ids:
        raise SystemExit("no videos with syllable_bouts.csv")
    print(f"videos={len(video_ids)}", flush=True)

    feat_cols = bout_feature_column_names()
    pieces: list[pd.DataFrame] = []
    for i, vid in enumerate(video_ids, start=1):
        print(f"[{i}/{len(video_ids)}] {vid}", flush=True)
        bouts_path = args.kpms_root / vid / "model" / "syllable_bouts.csv"
        bouts = load_bout_table(bouts_path)
        h5 = discover_sa_h5(args.h5_dir, vid)
        # Per-video z-score S/A/Ar (Sturman), then bout mean/range on those frames.
        feat, meta = load_sa_video_features(h5, quad_csv=args.quad_csv, video_stem=vid, zscore=True)
        lab_path = default_labels_path(bouts_path, args.scorer)
        y = covered = None
        if lab_path.is_file():
            lab = load_labels(lab_path, scorer=args.scorer)
            y, covered = paint_davis_frame_labels(lab, n_frames=int(meta["n_frames"]))
        rows = bout_rows_for_video(
            video_id=vid,
            feat_tx22=feat,
            bouts=bouts,
            y_frames=y,
            covered=covered,
            min_bout_frames=args.min_bout_frames,
        )
        pieces.append(rows)

    table = pd.concat(pieces, ignore_index=True)
    matrix_path = out_dir / "bout_sturman_mean_range.csv"
    table.to_csv(matrix_path, index=False)
    print(f"wrote {matrix_path} rows={len(table)}", flush=True)

    X = table.loc[:, feat_cols].to_numpy(dtype=np.float64)
    Z, mu, sd = standardize_bout_matrix(X)
    labels, clusterer = run_hdbscan(
        Z,
        min_cluster_size=args.min_cluster_size,
        min_samples=args.min_samples,
    )
    table = table.copy()
    table["cluster"] = labels
    table["outlier_score"] = getattr(clusterer, "outlier_scores_", np.full(len(table), np.nan))
    assigned_path = out_dir / "bout_clusters.csv"
    table.to_csv(assigned_path, index=False)

    enrich = cluster_rear_enrichment(table)
    enrich_path = out_dir / "cluster_rear_enrichment.csv"
    enrich.to_csv(enrich_path, index=False)

    n_clust = int((enrich["cluster"] >= 0).sum()) if not enrich.empty else 0
    n_noise = int((table["cluster"] < 0).sum())
    n_rear = int(table["is_rear"].sum())
    n_lab = int((table["label_maj"].astype(str).str.len() > 0).sum())
    top = enrich[~enrich["noise"]].head(8) if not enrich.empty else enrich

    meta = {
        "n_videos": len(video_ids),
        "video_ids": video_ids,
        "n_bouts": int(len(table)),
        "n_feature_cols": len(feat_cols),
        "features": "Sturman S1–S10, A1–A6, Ar1–Ar4 × (mean, range); per-video z-scored frames",
        "min_bout_frames": args.min_bout_frames,
        "min_cluster_size": args.min_cluster_size,
        "min_samples": args.min_samples,
        "scorer": args.scorer,
        "n_clusters": n_clust,
        "n_noise": n_noise,
        "n_bouts_with_label": n_lab,
        "n_rear_bouts": n_rear,
        "cluster_selection_method": "eom",
    }
    (out_dir / "run_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    print("\n=== cluster × rear enrichment (non-noise, top by frac_rear) ===", flush=True)
    if top.empty:
        print("(no enrichment — missing human labels?)", flush=True)
    else:
        print(top.to_string(index=False), flush=True)
    print(
        f"\nclusters={n_clust} noise={n_noise} labeled_bouts={n_lab} rear_bouts={n_rear}",
        flush=True,
    )
    print(f"wrote {assigned_path}", flush=True)
    print(f"wrote {enrich_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
