"""Goal C: all-raters Sturman MLP → fine-tune on Davis DOH labels.

1. Train one MLP on **pooled** Jin/Furkan/Oliver Sturman windows.
2. Leave-one-video-out fine-tune on Davis (honest holdout metrics).
3. Fine-tune on **all** Davis videos → deployment preds for the labeler.

Pred CSVs: ``pred_<video>_pooled_ft.csv`` (softmax ``p_*`` included).
"""

from __future__ import annotations

import copy
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from of_rear_classifier.davis_transfer import (
    _bout_metrics,
    _guess_fps,
    default_labels_csv,
    discover_sa_h5,
    paint_davis_frame_labels,
)
from of_rear_classifier.label_store import load_labels
from of_rear_classifier.labels import CLASS_NAMES, DEFAULT_CLASS, load_sturman_oft_labels
from of_rear_classifier.sa_features import load_sa_video_features
from of_rear_classifier.sturman_dlc import (
    DEFAULT_CUT_END,
    DEFAULT_CUT_START,
    DEFAULT_FPS,
    DEFAULT_LIKELIHOOD_CUTOFF,
    load_sturman_video_features,
)
from of_rear_classifier.sturman_loocv import EXPERIMENTERS, _labels_on_cut
from of_rear_classifier.train_torch import (
    CLASS_TO_IDX,
    features_to_window_xy,
    predict_classes,
    predict_proba,
    train_mlp,
)
from of_rear_classifier.window import DEFAULT_INTEGRATION_WINDOW

BEH_TYPES = ("Supported", "Unsupported", "Grooming")
PRED_TAG = "pooled_ft"

# How Davis windows enter fine-tune:
#   covered          — human-painted frames only (incl. explicit None)
#   fill_unscored_none — every frame; unscored gaps forced to None
#   covered_drop_none — human-painted behavior only (drop explicit None)
FT_MASK_MODES = ("covered", "fill_unscored_none", "covered_drop_none")


@dataclass
class FinetuneRow:
    video_id: str
    davis_scorer: str
    fold: str  # loocv | final
    n_eval: int
    frame_acc: float
    frame_acc_beh_only: float
    pred_none_frac: float
    supported_time_pred_s: float
    supported_time_exp_s: float
    unsupported_time_pred_s: float
    unsupported_time_exp_s: float
    grooming_time_pred_s: float
    grooming_time_exp_s: float
    supported_count_pred: int
    supported_count_exp: int
    unsupported_count_pred: int
    unsupported_count_exp: int
    ft_train_acc: float
    ft_train_n: int
    seconds: float


def _apply_conf_none(pred: np.ndarray, proba: np.ndarray, *, conf_min: float | None) -> np.ndarray:
    """Abstain to ``None`` when max softmax < ``conf_min``."""
    if conf_min is None:
        return pred
    out = np.asarray(pred, dtype=object).copy()
    mx = np.max(np.asarray(proba, dtype=np.float64), axis=1)
    out[mx < float(conf_min)] = DEFAULT_CLASS
    return out


def _ft_mask(y_win: np.ndarray, covered_win: np.ndarray, *, mode: str) -> np.ndarray:
    if mode == "covered":
        return covered_win.copy()
    if mode == "fill_unscored_none":
        return np.ones(len(y_win), dtype=bool)
    if mode == "covered_drop_none":
        return covered_win & (np.asarray(y_win, dtype=object) != DEFAULT_CLASS)
    raise ValueError(f"unknown ft_mask_mode={mode!r}; expected one of {FT_MASK_MODES}")


def _load_sturman_pooled(
    oft_root: Path,
    *,
    experimenters: tuple[str, ...] = EXPERIMENTERS,
    fps_sturman: float = DEFAULT_FPS,
    integration_window: int = DEFAULT_INTEGRATION_WINDOW,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    labels_path = oft_root / "Labels" / "AllLabDataOFT_final.csv"
    csv_dir = oft_root / "Output_DLC"
    sturman_labels = load_sturman_oft_labels(labels_path)
    id_dlc = sturman_labels.groupby("ID")["DLCFile"].first().astype(str).to_dict()
    video_ids = sorted(id_dlc.keys())

    feat_cache: dict[str, np.ndarray] = {}
    print(f"loading {len(video_ids)} Sturman DLC CSVs…", flush=True)
    t0 = time.perf_counter()
    for i, vid in enumerate(video_ids, start=1):
        feat_z, _meta = load_sturman_video_features(
            csv_dir / id_dlc[vid],
            likelihood_cutoff=DEFAULT_LIKELIHOOD_CUTOFF,
            cut_start=DEFAULT_CUT_START,
            cut_end=DEFAULT_CUT_END,
        )
        feat_cache[vid] = feat_z
        print(f"  [{i}/{len(video_ids)}] {vid} T={feat_z.shape[0]}", flush=True)
    print(f"sturman features {time.perf_counter() - t0:.1f}s", flush=True)

    xs, ys = [], []
    for exp in experimenters:
        for vid in video_ids:
            lab = sturman_labels[(sturman_labels["Experimenter"] == exp) & (sturman_labels["ID"] == vid)]
            y_frames = _labels_on_cut(
                lab,
                n_frames=feat_cache[vid].shape[0],
                fps=fps_sturman,
                cut_start=DEFAULT_CUT_START,
                keep_types=BEH_TYPES,
            )
            xw, yw = features_to_window_xy(
                feat_cache[vid], y_frames, integration_window=integration_window
            )
            xs.append(xw)
            ys.append(yw)
    return np.concatenate(xs, axis=0), np.concatenate(ys, axis=0), feat_cache


def _write_pred_csv(
    path: Path,
    *,
    centers: np.ndarray,
    y_win: np.ndarray,
    covered_win: np.ndarray,
    pred_all: np.ndarray,
    proba_all: np.ndarray,
) -> None:
    out = {
        "frame": centers,
        "y_true": np.asarray(y_win, dtype=str),
        "y_pred": np.asarray(pred_all, dtype=str),
        "covered": covered_win.astype(int),
    }
    for name, idx in CLASS_TO_IDX.items():
        out[f"p_{name}"] = proba_all[:, idx]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(out).to_csv(path, index=False, quoting=1)


def run_davis_finetune(
    *,
    oft_root: Path,
    davis_videos: list[str],
    sa_h5_dir: Path,
    kpms_root: Path,
    quad_csv: Path,
    davis_scorer: str,
    out_dir: Path,
    pred_dir: Path,
    sturman_epochs: int = 10,
    ft_epochs: int = 5,
    ft_lr: float = 1e-4,
    batch_size: int = 256,
    device: str | None = None,
    seed: int = 0,
    avgbool_window: int = 10,
    integration_window: int = DEFAULT_INTEGRATION_WINDOW,
    run_loocv: bool = True,
    ft_mask_mode: str = "covered",
    pred_conf_min: float | None = None,
    pred_tag: str = PRED_TAG,
    sturman_pooled_pt: Path | None = None,
) -> pd.DataFrame:
    if ft_mask_mode not in FT_MASK_MODES:
        raise ValueError(f"ft_mask_mode={ft_mask_mode!r}; expected {FT_MASK_MODES}")
    oft_root = Path(oft_root)
    out_dir = Path(out_dir)
    pred_dir = Path(pred_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pred_dir.mkdir(parents=True, exist_ok=True)
    w = int(integration_window)

    if sturman_pooled_pt is not None and Path(sturman_pooled_pt).is_file():
        print(f"loading Sturman pooled weights {sturman_pooled_pt}…", flush=True)
        from of_rear_classifier.mlp import MlpSpec, build_torch_mlp

        blob = torch.load(sturman_pooled_pt, map_location="cpu", weights_only=False)
        spec = MlpSpec(n_in=22 * (2 * w + 1), n_classes=len(CLASS_NAMES))
        model0 = build_torch_mlp(spec)
        model0.load_state_dict(blob["state_dict"])
        base_acc = float(blob.get("train_acc", float("nan")))
        base_n = int(blob.get("n_train", 0))

        class _Base:
            model = model0
            train_acc = base_acc
            n_train = base_n

        base = _Base()
        print(f"  reused train_acc={base.train_acc:.3f} n={base.n_train}", flush=True)
    else:
        x_stu, y_stu, _feat_cache = _load_sturman_pooled(oft_root, integration_window=integration_window)
        print(
            f"\ntraining pooled Sturman MLP (all raters) n={len(y_stu)} epochs={sturman_epochs}…",
            flush=True,
        )
        base = train_mlp(
            x_stu,
            y_stu,
            epochs=sturman_epochs,
            batch_size=batch_size,
            seed=seed,
            device=device,
        )
        print(f"  pooled train_acc={base.train_acc:.3f} n={base.n_train}", flush=True)
        torch.save(
            {"state_dict": base.model.state_dict(), "train_acc": base.train_acc, "n_train": base.n_train},
            out_dir / "sturman_pooled.pt",
        )

    # --- Davis feature + label cache ---
    davis: dict[str, dict] = {}
    for vi, video_id in enumerate(davis_videos, start=1):
        h5 = discover_sa_h5(sa_h5_dir, video_id)
        print(f"\n[{vi}/{len(davis_videos)}] Davis {video_id}: {h5.name}", flush=True)
        feat_z, meta = load_sa_video_features(h5, quad_csv=quad_csv, video_stem=video_id)
        n_frames = int(meta["n_frames"])
        fps = _guess_fps(video_id)
        lab_path = default_labels_csv(kpms_root, video_id, davis_scorer)
        if not lab_path.is_file():
            raise FileNotFoundError(f"missing Davis labels: {lab_path}")
        davis_lab = load_labels(lab_path, scorer=davis_scorer)
        y_true_full, covered = paint_davis_frame_labels(davis_lab, n_frames=n_frames)
        x_all, y_win = features_to_window_xy(feat_z, y_true_full, integration_window=integration_window)
        covered_win = covered[w : n_frames - w]
        assert y_win is not None
        mask = _ft_mask(y_win, covered_win, mode=ft_mask_mode)
        if not np.any(mask):
            raise RuntimeError(f"{video_id}: empty fine-tune mask mode={ft_mask_mode}")
        y_ft = y_win[mask]
        n_none = int(np.sum(y_ft == DEFAULT_CLASS))
        davis[video_id] = {
            "x_all": x_all,
            "y_win": y_win,
            "covered_win": covered_win,
            "x_ft": x_all[mask],
            "y_ft": y_ft,
            "n_frames": n_frames,
            "fps": fps,
            "centers": np.arange(w, n_frames - w),
            "lab_path": str(lab_path),
            "n_covered": int(covered_win.sum()),
            "n_ft": int(mask.sum()),
            "n_ft_none": n_none,
        }
        print(
            f"  covered={int(covered_win.sum())} ft_mask={int(mask.sum())} "
            f"(None={n_none}) mode={ft_mask_mode} fps≈{fps:.2f}",
            flush=True,
        )

    rows: list[FinetuneRow] = []

    def _eval_fold(
        model,
        video_id: str,
        *,
        fold: str,
        ft_train_acc: float,
        ft_train_n: int,
        fold_t0: float,
        write_pred: bool,
    ) -> FinetuneRow:
        d = davis[video_id]
        pred_raw = predict_classes(model, d["x_all"], device=device)
        proba_all = predict_proba(model, d["x_all"], device=device)
        pred_all = _apply_conf_none(pred_raw, proba_all, conf_min=pred_conf_min)
        # Fair frame acc: human-covered frames only (explicit labels).
        mask = d["covered_win"]
        pred = pred_all[mask]
        y_te = d["y_win"][mask]
        frame_acc = float(np.mean(pred == y_te)) if np.any(mask) else float("nan")
        beh = y_te != DEFAULT_CLASS
        frame_acc_beh = float(np.mean(pred[beh] == y_te[beh])) if np.any(beh) else float("nan")
        pred_none_frac = float(np.mean(pred_all == DEFAULT_CLASS))
        bout = _bout_metrics(pred_all, d["y_win"], fps=d["fps"], avgbool_window=avgbool_window)
        row = FinetuneRow(
            video_id=video_id,
            davis_scorer=davis_scorer,
            fold=fold,
            n_eval=int(mask.sum()),
            frame_acc=frame_acc,
            frame_acc_beh_only=frame_acc_beh,
            pred_none_frac=pred_none_frac,
            ft_train_acc=ft_train_acc,
            ft_train_n=ft_train_n,
            seconds=time.perf_counter() - fold_t0,
            **bout,
        )
        print(
            f"  [{fold}/{video_id}] acc={frame_acc:.3f} acc_beh={frame_acc_beh:.3f} "
            f"none_frac={pred_none_frac:.3f} "
            f"sup_t {row.supported_time_pred_s:.1f}/{row.supported_time_exp_s:.1f}s "
            f"unsup_t {row.unsupported_time_pred_s:.1f}/{row.unsupported_time_exp_s:.1f}s",
            flush=True,
        )
        if write_pred:
            _write_pred_csv(
                pred_dir / f"pred_{video_id}_{pred_tag}.csv",
                centers=d["centers"],
                y_win=d["y_win"],
                covered_win=d["covered_win"],
                pred_all=pred_all,
                proba_all=proba_all,
            )
        return row

    # --- LOOCV ---
    if run_loocv:
        print(f"\nLOOCV fine-tune ({len(davis_videos)} folds) lr={ft_lr:g} epochs={ft_epochs}…", flush=True)
        for hi, holdout in enumerate(davis_videos, start=1):
            fold_t0 = time.perf_counter()
            train_ids = [v for v in davis_videos if v != holdout]
            x_ft = np.concatenate([davis[v]["x_ft"] for v in train_ids], axis=0)
            y_ft = np.concatenate([davis[v]["y_ft"] for v in train_ids], axis=0)
            model = copy.deepcopy(base.model)
            ft = train_mlp(
                x_ft,
                y_ft,
                epochs=ft_epochs,
                batch_size=batch_size,
                lr=ft_lr,
                seed=seed + hi,
                device=device,
                model=model,
            )
            print(
                f"[{hi}/{len(davis_videos)}] holdout={holdout} "
                f"ft_acc={ft.train_acc:.3f} n={ft.n_train}",
                flush=True,
            )
            rows.append(
                _eval_fold(
                    ft.model,
                    holdout,
                    fold="loocv",
                    ft_train_acc=ft.train_acc,
                    ft_train_n=ft.n_train,
                    fold_t0=fold_t0,
                    write_pred=False,
                )
            )

    # --- Final model on all Davis ---
    print(f"\nfinal fine-tune on all {len(davis_videos)} Davis videos…", flush=True)
    fold_t0 = time.perf_counter()
    x_ft = np.concatenate([davis[v]["x_ft"] for v in davis_videos], axis=0)
    y_ft = np.concatenate([davis[v]["y_ft"] for v in davis_videos], axis=0)
    final_model = copy.deepcopy(base.model)
    ft_all = train_mlp(
        x_ft,
        y_ft,
        epochs=ft_epochs,
        batch_size=batch_size,
        lr=ft_lr,
        seed=seed + 99,
        device=device,
        model=final_model,
    )
    print(f"  final ft_acc={ft_all.train_acc:.3f} n={ft_all.n_train}", flush=True)
    torch.save(
        {
            "state_dict": ft_all.model.state_dict(),
            "train_acc": ft_all.train_acc,
            "n_train": ft_all.n_train,
            "ft_epochs": ft_epochs,
            "ft_lr": ft_lr,
            "davis_videos": list(davis_videos),
            "davis_scorer": davis_scorer,
            "pred_tag": pred_tag,
            "ft_mask_mode": ft_mask_mode,
            "pred_conf_min": pred_conf_min,
        },
        out_dir / "davis_pooled_ft.pt",
    )
    for video_id in davis_videos:
        rows.append(
            _eval_fold(
                ft_all.model,
                video_id,
                fold="final",
                ft_train_acc=ft_all.train_acc,
                ft_train_n=ft_all.n_train,
                fold_t0=fold_t0,
                write_pred=True,
            )
        )

    df = pd.DataFrame([asdict(r) for r in rows])
    metrics_path = out_dir / "finetune_metrics.csv"
    df.to_csv(metrics_path, index=False)

    summary: dict = {
        "n_davis_videos": len(davis_videos),
        "davis_videos": list(davis_videos),
        "davis_scorer": davis_scorer,
        "pred_tag": pred_tag,
        "ft_mask_mode": ft_mask_mode,
        "pred_conf_min": pred_conf_min,
        "pred_dir": str(pred_dir),
        "sturman_pooled_train_acc": float(base.train_acc),
        "sturman_pooled_n": int(base.n_train),
        "final_ft_train_acc": float(ft_all.train_acc),
        "final_ft_n": int(ft_all.n_train),
        "ft_epochs": ft_epochs,
        "ft_lr": ft_lr,
        "class_names": list(CLASS_NAMES),
    }
    if run_loocv:
        lo = df[df["fold"] == "loocv"]
        summary["loocv"] = {
            "mean_frame_acc": float(lo["frame_acc"].mean()),
            "mean_frame_acc_beh_only": float(lo["frame_acc_beh_only"].mean()),
            "mean_pred_none_frac": float(lo["pred_none_frac"].mean()),
            "n_folds": int(len(lo)),
        }
    fin = df[df["fold"] == "final"]
    summary["final_on_train"] = {
        "mean_frame_acc": float(fin["frame_acc"].mean()),
        "mean_frame_acc_beh_only": float(fin["frame_acc_beh_only"].mean()),
        "mean_pred_none_frac": float(fin["pred_none_frac"].mean()),
        "note": "optimistic — same videos used to fine-tune; prefer loocv for claims",
    }
    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    print(f"wrote {metrics_path}", flush=True)
    print(f"wrote {summary_path}", flush=True)
    print(f"preds → {pred_dir}/pred_*_{pred_tag}.csv", flush=True)
    return df
