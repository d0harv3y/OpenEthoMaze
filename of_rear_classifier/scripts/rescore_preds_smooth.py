"""Apply Sturman SmoothLabel (±window) to existing MLP pred CSVs → PI bout table.

Example::

    uv run python of_rear_classifier/scripts/rescore_preds_smooth.py --window 5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from of_rear_classifier.bout import bout_count, bout_time_s, smooth_labels
from of_rear_classifier.davis_transfer import _guess_fps

BEH = ("Supported", "Unsupported", "Grooming")
DEFAULT_VIDEOS = (
    "133,29,154,94,247,181,85,75,141,103,241,210,86,68,148,119,228,191"
)


def _parse_videos(s: str) -> list[str]:
    out: list[str] = []
    for part in s.split(","):
        t = part.strip()
        if not t:
            continue
        if t.lower().startswith("test"):
            out.append(t if t.startswith("Test") else f"Test {t.split()[-1]}")
        else:
            out.append(f"Test {t}")
    return out


def _load_pred(path: Path) -> pd.DataFrame:
    # "None" must stay a string (pandas otherwise → NaN)
    return pd.read_csv(path, keep_default_na=False)


def _bout_row(pred: np.ndarray, y_true: np.ndarray, *, fps: float) -> dict:
    row: dict = {}
    for name in BEH:
        p = pred == name
        e = y_true == name
        row[f"{name.lower()}_time_pred_s"] = bout_time_s(p, fps)
        row[f"{name.lower()}_time_exp_s"] = bout_time_s(e, fps)
        row[f"{name.lower()}_count_pred"] = bout_count(p)
        row[f"{name.lower()}_count_exp"] = bout_count(e)
    return row


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--pred-dir",
        type=Path,
        default=Path(r"D:\Open Field Frailty\base_transfer_pred"),
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=_ROOT / "runs" / "frailty_rear_pi",
    )
    p.add_argument("--window", type=int, default=5, help="SmoothLabel ±window (Sturman/BehaviorFlow)")
    p.add_argument(
        "--videos",
        type=str,
        default=DEFAULT_VIDEOS,
        help="Comma Test ids, or 'all' to discover from pred-dir for each tag",
    )
    p.add_argument(
        "--tags",
        type=str,
        default="pooled_ft,pooled_ft_fill,pooled_ft_p08",
        help="comma list of pred tags to rescore",
    )
    p.add_argument(
        "--write-smoothed-preds",
        action="store_true",
        help="also write pred_<vid>_<tag>_s{window}.csv",
    )
    args = p.parse_args(argv)

    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    w = int(args.window)
    discover_all = str(args.videos).strip().lower() == "all"

    def _videos_for_tag(tag: str) -> list[str]:
        if not discover_all:
            return _parse_videos(args.videos)
        prefix = f"pred_"
        suffix = f"_{tag}.csv"
        found: list[str] = []
        for path in sorted(Path(args.pred_dir).glob(f"pred_*_{tag}.csv")):
            name = path.name
            if name.endswith(f"_s{w}.csv"):
                continue  # skip already-smoothed sidecars
            if not (name.startswith(prefix) and name.endswith(suffix)):
                continue
            found.append(name[len(prefix) : -len(suffix)])
        return found

    rows: list[dict] = []
    for tag in tags:
        videos = _videos_for_tag(tag)
        print(f"tag={tag} n_videos={len(videos)} discover_all={discover_all}", flush=True)
        for video_id in videos:
            path = args.pred_dir / f"pred_{video_id}_{tag}.csv"
            if not path.is_file():
                print(f"missing {path}", flush=True)
                continue
            df = _load_pred(path)
            y_true = df["y_true"].astype(object).to_numpy()
            # unscored centers were written as "None" string in y_true for uncovered…
            # covered flag marks human paint; for exp bout time use covered behavior only
            # (uncovered stays None / not a behavior) — same as painted stream.
            pred_raw = df["y_pred"].astype(object).to_numpy()
            pred_s = smooth_labels(pred_raw, window=w)
            fps = _guess_fps(video_id)

            covered = df["covered"].astype(int).astype(bool).to_numpy()
            # frame acc on covered, raw vs smoothed pred
            y_c = y_true[covered]
            acc_raw = float(np.mean(pred_raw[covered] == y_c)) if covered.any() else float("nan")
            acc_s = float(np.mean(pred_s[covered] == y_c)) if covered.any() else float("nan")
            none_raw = float(np.mean(pred_raw.astype(str) == "None"))
            none_s = float(np.mean(pred_s.astype(str) == "None"))

            raw = _bout_row(pred_raw, y_true, fps=fps)
            sm = _bout_row(pred_s, y_true, fps=fps)
            for mode, bout, acc, none_f in (
                ("raw", raw, acc_raw, none_raw),
                (f"smooth_{w}", sm, acc_s, none_s),
            ):
                rows.append(
                    {
                        "video_id": video_id,
                        "pred_tag": tag,
                        "post": mode,
                        "fps": fps,
                        "covered_acc": acc,
                        "pred_none_frac": none_f,
                        **bout,
                    }
                )

            if args.write_smoothed_preds:
                out = df.copy()
                out["y_pred"] = pred_s.astype(str)
                out_path = args.pred_dir / f"pred_{video_id}_{tag}_s{w}.csv"
                out.to_csv(out_path, index=False, quoting=1)

    detail = pd.DataFrame(rows)
    detail_path = out_dir / f"bout_detail_smooth{w}.csv"
    detail.to_csv(detail_path, index=False)

    # PI summary: per tag × post, pooled time ratios + mean covered acc
    summary_rows: list[dict] = []
    for (tag, post), g in detail.groupby(["pred_tag", "post"], sort=False):
        s: dict = {
            "pred_tag": tag,
            "post": post,
            "n_videos": int(len(g)),
            "mean_covered_acc": float(g["covered_acc"].mean()),
            "mean_pred_none_frac": float(g["pred_none_frac"].mean()),
        }
        for name in BEH:
            k = name.lower()
            pred_t = float(g[f"{k}_time_pred_s"].sum())
            exp_t = float(g[f"{k}_time_exp_s"].sum())
            pred_c = int(g[f"{k}_count_pred"].sum())
            exp_c = int(g[f"{k}_count_exp"].sum())
            s[f"{k}_time_pred_s"] = pred_t
            s[f"{k}_time_exp_s"] = exp_t
            s[f"{k}_time_ratio"] = pred_t / exp_t if exp_t else float("nan")
            s[f"{k}_count_pred"] = pred_c
            s[f"{k}_count_exp"] = exp_c
            s[f"{k}_count_ratio"] = pred_c / exp_c if exp_c else float("nan")
        summary_rows.append(s)

    summary = pd.DataFrame(summary_rows)
    summary_path = out_dir / f"pi_rear_bout_summary_smooth{w}.csv"
    summary.to_csv(summary_path, index=False)

    meta = {
        "window": w,
        "smooth": "Sturman SmoothLabel (DLCAnalyzer / BehaviorFlow ±window mode)",
        "recipe_note": (
            "pooled_ft_fill keeps None as a trained class + argmax (closer to Sturman); "
            "pooled_ft_p08 drops None in FT and abstains via max-p gate (extra vs recipe). "
            "SmoothLabel(5) is the documented post-class cleanup."
        ),
        "pi_story": (
            "No EthoVision Behavior module; Sturman et al. show DLC+MLP rearing scoring "
            "matches/exceeds commercial solutions. We follow that recipe: skeletal features → "
            "MLP (None/Supported/Unsupported/Grooming) → SmoothLabel(±5) → bout time/count."
        ),
        "detail_csv": str(detail_path),
        "summary_csv": str(summary_path),
        "videos": videos,
        "tags": tags,
    }
    meta_path = out_dir / f"pi_rear_readme_smooth{w}.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(summary.to_string(index=False, float_format=lambda x: f"{x:.3f}"), flush=True)
    print(f"\nwrote {summary_path}", flush=True)
    print(f"wrote {detail_path}", flush=True)
    print(f"wrote {meta_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
