"""Apply a saved Davis fine-tune MLP to SA-TVM videos (cohort predictions)."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from of_rear_classifier.bout import DEFAULT_SMOOTH_LABEL_WINDOW, bout_count, bout_time_s, smooth_labels
from of_rear_classifier.davis_finetune import _write_pred_csv
from of_rear_classifier.davis_transfer import discover_sa_h5, paint_davis_frame_labels
from of_rear_classifier.fit_sa_video_kpms import discover_sa_h5s
from of_rear_classifier.label_store import default_labels_path, load_labels
from of_rear_classifier.labels import CLASS_NAMES, DEFAULT_CLASS
from of_rear_classifier.mlp import MlpSpec, build_torch_mlp
from of_rear_classifier.sa_features import load_sa_video_features, stem_from_sa_h5
from of_rear_classifier.train_torch import features_to_window_xy, predict_classes, predict_proba
from of_rear_classifier.window import DEFAULT_INTEGRATION_WINDOW


def load_ft_checkpoint(pt_path: Path, *, integration_window: int = DEFAULT_INTEGRATION_WINDOW):
    blob = torch.load(pt_path, map_location="cpu", weights_only=False)
    w = int(integration_window)
    n_in = 22 * (2 * w + 1)
    spec = MlpSpec(n_in=n_in, n_classes=len(CLASS_NAMES))
    model = build_torch_mlp(spec)
    model.load_state_dict(blob["state_dict"])
    model.eval()
    return model, blob


def discover_video_ids(h5_dir: Path) -> list[str]:
    return [stem_from_sa_h5(p) for p in discover_sa_h5s(h5_dir)]


def apply_one_video(
    *,
    model,
    video_id: str,
    h5_dir: Path,
    quad_csv: Path,
    pred_dir: Path,
    pred_tag: str,
    integration_window: int,
    device: str | None,
    kpms_root: Path | None,
    scorer: str,
    smooth_window: int,
    overwrite: bool,
) -> dict:
    raw_path = pred_dir / f"pred_{video_id}_{pred_tag}.csv"
    s_path = pred_dir / f"pred_{video_id}_{pred_tag}_s{int(smooth_window)}.csv"
    if raw_path.is_file() and s_path.is_file() and not overwrite:
        return {"video_id": video_id, "status": "skip_exists", "raw": str(raw_path)}

    h5 = discover_sa_h5(h5_dir, video_id)
    feat_z, meta = load_sa_video_features(h5, quad_csv=quad_csv, video_stem=video_id, zscore=True)
    n_frames = int(meta["n_frames"])
    w = int(integration_window)
    y_true = np.full(n_frames, DEFAULT_CLASS, dtype=object)
    covered = np.zeros(n_frames, dtype=bool)
    if kpms_root is not None:
        bouts_path = Path(kpms_root) / video_id / "model" / "syllable_bouts.csv"
        lab_path = default_labels_path(bouts_path, scorer)
        if lab_path.is_file():
            lab = load_labels(lab_path, scorer=scorer)
            y_true, covered = paint_davis_frame_labels(lab, n_frames=n_frames)

    x_all, y_win = features_to_window_xy(feat_z, y_true, integration_window=w)
    covered_win = covered[w : n_frames - w]
    centers = np.arange(w, n_frames - w)
    pred = predict_classes(model, x_all, device=device)
    proba = predict_proba(model, x_all, device=device)
    _write_pred_csv(
        raw_path,
        centers=centers,
        y_win=y_win,
        covered_win=covered_win,
        pred_all=pred,
        proba_all=proba,
    )
    pred_s = smooth_labels(pred, window=int(smooth_window))
    # Re-write smooth file with same schema (probs from raw stream).
    _write_pred_csv(
        s_path,
        centers=centers,
        y_win=y_win,
        covered_win=covered_win,
        pred_all=pred_s,
        proba_all=proba,
    )
    return {
        "video_id": video_id,
        "status": "wrote",
        "n_frames": n_frames,
        "n_pred": int(len(pred)),
        "n_covered": int(covered_win.sum()),
        "raw": str(raw_path),
        "smooth": str(s_path),
    }


def eval_pred_csv(path: Path, *, fps: float = 30.0) -> dict:
    """Covered-frame accuracy + bout time/count vs y_true (when covered)."""
    # "None" is a real class label — do not let pandas turn it into NaN.
    df = pd.read_csv(path, keep_default_na=False)
    y = df["y_true"].astype(str).to_numpy()
    p = df["y_pred"].astype(str).to_numpy()
    cov = df["covered"].astype(int).to_numpy().astype(bool)
    out: dict = {
        "pred_csv": str(path),
        "n_frames": int(len(df)),
        "n_covered": int(cov.sum()),
        "frame_acc": float("nan"),
        "frame_acc_beh_only": float("nan"),
        "pred_none_frac": float(np.mean(p == DEFAULT_CLASS)),
    }
    if cov.any():
        out["frame_acc"] = float(np.mean(p[cov] == y[cov]))
        beh = cov & (y != DEFAULT_CLASS)
        if beh.any():
            out["frame_acc_beh_only"] = float(np.mean(p[beh] == y[beh]))
    for name in ("Supported", "Unsupported", "Grooming"):
        out[f"{name.lower()}_time_pred_s"] = bout_time_s(p == name, fps)
        out[f"{name.lower()}_count_pred"] = bout_count(p == name)
        if cov.any():
            # Expected on full stream using y_true only where covered; elsewhere treat as None.
            y_exp = np.where(cov, y, DEFAULT_CLASS)
            out[f"{name.lower()}_time_exp_s"] = bout_time_s(y_exp == name, fps)
            out[f"{name.lower()}_count_exp"] = bout_count(y_exp == name)
        else:
            out[f"{name.lower()}_time_exp_s"] = float("nan")
            out[f"{name.lower()}_count_exp"] = 0
    return out


def apply_cohort(
    *,
    checkpoint: Path,
    h5_dir: Path,
    quad_csv: Path,
    pred_dir: Path,
    video_ids: list[str] | None = None,
    pred_tag: str = "pooled_ft_fill",
    kpms_root: Path | None = None,
    scorer: str = "DOH",
    integration_window: int = DEFAULT_INTEGRATION_WINDOW,
    smooth_window: int = DEFAULT_SMOOTH_LABEL_WINDOW,
    device: str | None = None,
    overwrite: bool = False,
    max_videos: int = 0,
) -> pd.DataFrame:
    model, blob = load_ft_checkpoint(checkpoint, integration_window=integration_window)
    if device is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"
    model = model.to(device)
    ids = video_ids or discover_video_ids(h5_dir)
    if max_videos and max_videos > 0:
        ids = ids[: int(max_videos)]
    pred_dir = Path(pred_dir)
    pred_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    t0 = time.perf_counter()
    for i, vid in enumerate(ids, start=1):
        print(f"[{i}/{len(ids)}] {vid}", flush=True)
        try:
            row = apply_one_video(
                model=model,
                video_id=vid,
                h5_dir=h5_dir,
                quad_csv=quad_csv,
                pred_dir=pred_dir,
                pred_tag=pred_tag,
                integration_window=integration_window,
                device=device,
                kpms_root=kpms_root,
                scorer=scorer,
                smooth_window=smooth_window,
                overwrite=overwrite,
            )
        except Exception as e:  # keep cohort going
            row = {"video_id": vid, "status": f"error: {e}"}
            print(f"  ERROR {vid}: {e}", flush=True)
        rows.append(row)
        if i % 10 == 0 or i == len(ids):
            elapsed = time.perf_counter() - t0
            rate = i / elapsed if elapsed > 0 else 0
            print(f"  … {i}/{len(ids)}  {rate:.2f} vid/s", flush=True)
    meta = {
        "checkpoint": str(checkpoint),
        "pred_tag": pred_tag,
        "pred_dir": str(pred_dir),
        "n_videos": len(ids),
        "ft_videos": blob.get("davis_videos"),
        "ft_mask_mode": blob.get("ft_mask_mode"),
        "smooth_window": smooth_window,
        "device": device,
    }
    (pred_dir / f"apply_{pred_tag}_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return pd.DataFrame(rows)
