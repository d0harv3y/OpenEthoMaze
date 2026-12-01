"""Apply ``davis_pooled_ft.pt`` (fill / no second rater) to the full SA cohort.

Writes ``pred_<video>_<tag>.csv`` and SmoothLabel ``…_s5.csv`` under ``--pred-dir``.
Then evaluates covered-frame metrics on DOH-labeled videos **not** in the FT set.

Example (PowerShell)::

    uv sync --extra sleap
    uv run python of_rear_classifier/scripts/apply_pooled_ft_preds.py `
      --checkpoint of_rear_classifier/runs/davis_finetune_fill/davis_pooled_ft.pt `
      --h5-dir "D:/Open Field Frailty/Open Field - superanimal" `
      --quad-csv "D:/DeepLabCut/of_frailty/floor_quads/floor_quads.csv" `
      --kpms-root "D:/Open Field Frailty/Open Field - kpms_sa13_per_video" `
      --pred-dir "D:/Open Field Frailty/base_transfer_pred" `
      --pred-tag pooled_ft_fill `
      --out-dir of_rear_classifier/runs/apply_pooled_ft_fill_cohort
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

_PKG = Path(__file__).resolve().parents[1]
_ROOT = Path(__file__).resolve().parents[2]
for p in (_PKG, _ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from of_rear_classifier.apply_ft_preds import (  # noqa: E402
    apply_cohort,
    discover_video_ids,
    eval_pred_csv,
)
from of_rear_classifier.label_store import default_labels_path  # noqa: E402


def _parse_ids(raw: str | None) -> list[str] | None:
    if not raw or not str(raw).strip():
        return None
    return [x.strip() for x in str(raw).split(",") if x.strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint", type=Path, required=True)
    p.add_argument("--h5-dir", type=Path, required=True)
    p.add_argument("--quad-csv", type=Path, required=True)
    p.add_argument("--pred-dir", type=Path, required=True)
    p.add_argument("--kpms-root", type=Path, default=None, help="For DOH labels + held-out eval")
    p.add_argument("--pred-tag", type=str, default="pooled_ft_fill")
    p.add_argument("--scorer", type=str, default="DOH")
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--video-ids", type=str, default=None, help="Comma list; default=all H5 stems")
    p.add_argument("--max-videos", type=int, default=0)
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--skip-apply", action="store_true", help="Only run held-out eval on existing preds")
    p.add_argument("--smooth-window", type=int, default=5)
    p.add_argument("--fps", type=float, default=30.0, help="Bout time conversion for eval summary")
    args = p.parse_args(argv)

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # FT train set from checkpoint
    import torch

    blob = torch.load(args.checkpoint, map_location="cpu", weights_only=False)
    ft_videos = set(str(v) for v in (blob.get("davis_videos") or []))
    print(f"FT train videos n={len(ft_videos)} tag={blob.get('pred_tag')}", flush=True)

    if not args.skip_apply:
        apply_log = apply_cohort(
            checkpoint=args.checkpoint,
            h5_dir=args.h5_dir,
            quad_csv=args.quad_csv,
            pred_dir=args.pred_dir,
            video_ids=_parse_ids(args.video_ids),
            pred_tag=args.pred_tag,
            kpms_root=args.kpms_root,
            scorer=args.scorer,
            smooth_window=args.smooth_window,
            overwrite=args.overwrite,
            max_videos=args.max_videos,
        )
        apply_log.to_csv(out_dir / "apply_log.csv", index=False)
        print(f"wrote {out_dir / 'apply_log.csv'}", flush=True)
        print(apply_log["status"].value_counts().to_string(), flush=True)

    # Held-out eval: DOH label present, video not in FT set
    eval_rows = []
    if args.kpms_root is not None:
        labeled = []
        for d in sorted(Path(args.kpms_root).iterdir()):
            if not d.is_dir():
                continue
            lab = default_labels_path(d / "model" / "syllable_bouts.csv", args.scorer)
            if lab.is_file():
                labeled.append(d.name)
        heldout = [v for v in labeled if v not in ft_videos]
        train_lab = [v for v in labeled if v in ft_videos]
        print(f"DOH-labeled={len(labeled)} heldout={heldout} train_labeled={len(train_lab)}", flush=True)

        for split, vids in (("heldout", heldout), ("ft_train", train_lab)):
            for vid in vids:
                for kind, suffix in (
                    ("raw", f"pred_{vid}_{args.pred_tag}.csv"),
                    ("smooth", f"pred_{vid}_{args.pred_tag}_s{args.smooth_window}.csv"),
                ):
                    path = args.pred_dir / suffix
                    if not path.is_file():
                        eval_rows.append(
                            {"video_id": vid, "split": split, "post": kind, "status": "missing_pred"}
                        )
                        continue
                    m = eval_pred_csv(path, fps=args.fps)
                    m.update({"video_id": vid, "split": split, "post": kind, "status": "ok"})
                    eval_rows.append(m)

    if eval_rows:
        ev = pd.DataFrame(eval_rows)
        ev_path = out_dir / "eval_by_video.csv"
        ev.to_csv(ev_path, index=False)
        print(f"wrote {ev_path}", flush=True)
        ok = ev[ev["status"] == "ok"]
        if not ok.empty:
            summary = (
                ok.groupby(["split", "post"], sort=False)[["frame_acc", "frame_acc_beh_only", "pred_none_frac"]]
                .mean()
                .reset_index()
            )
            summary_path = out_dir / "eval_summary.csv"
            summary.to_csv(summary_path, index=False)
            print("\n=== mean covered-frame metrics ===", flush=True)
            print(summary.to_string(index=False), flush=True)
            print(f"wrote {summary_path}", flush=True)
        (out_dir / "heldout_videos.json").write_text(
            json.dumps(
                {
                    "ft_videos": sorted(ft_videos),
                    "heldout_doh": [r["video_id"] for r in eval_rows if r.get("split") == "heldout"],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    else:
        print("no kpms-root / DOH labels → skipped held-out eval", flush=True)

    # Quick inventory of pred coverage
    all_ids = discover_video_ids(args.h5_dir)
    have = sum(1 for v in all_ids if (args.pred_dir / f"pred_{v}_{args.pred_tag}_s{args.smooth_window}.csv").is_file())
    print(f"\npred coverage {args.pred_tag}_s{args.smooth_window}: {have}/{len(all_ids)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
