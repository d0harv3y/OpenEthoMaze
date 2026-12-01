"""Exploratory PC1 of Parks video items (no weight) — unofficial, not an FI.

Stratified violins by genotype × sex × age_group from ``oem_parks_fi_session.csv``.

Example::

    uv run --extra dev python of_rear_classifier/scripts/plot_parks_pc1_exploratory.py `
      --parks-csv of_rear_classifier/runs/frailty_pi_unofficial_cohort/oem_parks_fi_session.csv `
      --out-dir of_rear_classifier/runs/frailty_pi_unofficial_cohort
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Seven video Parks items (body weight omitted — not available).
FEATURE_COLS = [
    "path_length_cm",
    "max_move_bout_distance_cm",
    "move_duration_s",
    "percent_time_moving",
    "meander_deg_per_cm",
    "mean_speed_cms",
    "rearing_frequency",
]


def _pca_z(X: np.ndarray, *, n_components: int = 2) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Column z-score + PCA via SVD. Returns (scores, components, var_frac)."""
    mu = X.mean(axis=0)
    sd = X.std(axis=0, ddof=0)
    sd = np.where(sd > 1e-12, sd, 1.0)
    Z = (X - mu) / sd
    # Z = U S Vt  → scores = U S, loadings = Vt
    _u, s, vt = np.linalg.svd(Z, full_matrices=False)
    scores = _u[:, :n_components] * s[:n_components]
    components = vt[:n_components]
    var = (s**2) / max(len(X) - 1, 1)
    var_frac = var / var.sum()
    return scores, components, var_frac[:n_components]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--parks-csv", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument(
        "--strata",
        type=str,
        default="genotype,sex,age_group",
        help="Comma-separated columns for facet / color",
    )
    p.add_argument(
        "--bin-index",
        type=int,
        default=0,
        help="If parks CSV is per-bin grain, keep this bin_index only (default first bin)",
    )
    args = p.parse_args(argv)

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(args.parks_csv)
    strata = [c.strip() for c in args.strata.split(",") if c.strip()]
    missing = [c for c in FEATURE_COLS + strata if c not in df.columns]
    if missing:
        raise SystemExit(f"missing columns: {missing}")

    if "bin_index" in df.columns:
        df = df[df["bin_index"].astype(int) == int(args.bin_index)].copy()
        print(f"filtered to bin_index={args.bin_index} n={len(df)}", flush=True)

    use = df.dropna(subset=FEATURE_COLS).copy()
    # Drop sample-key typos that are not sex labels (e.g. date strings).
    sex_ok = {"male", "female", "m", "f"}
    if "sex" in use.columns:
        before = len(use)
        use = use[use["sex"].astype(str).str.strip().str.lower().isin(sex_ok)].copy()
        # normalize display
        use["sex"] = use["sex"].astype(str).str.strip().str.lower().map(
            {"m": "Male", "male": "Male", "f": "female", "female": "female"}
        )
        if len(use) < before:
            print(f"dropped {before - len(use)} rows with non-sex 'sex' labels", flush=True)
    X = use[FEATURE_COLS].to_numpy(dtype=float)
    scores, components, var = _pca_z(X, n_components=2)
    use["pc1"] = scores[:, 0]
    use["pc2"] = scores[:, 1]
    loadings = pd.DataFrame(
        {
            "feature": FEATURE_COLS,
            "pc1_loading": components[0],
            "pc2_loading": components[1],
        }
    )
    scores_path = out_dir / "exploratory_parks7_pc_scores.csv"
    load_path = out_dir / "exploratory_parks7_pc_loadings.csv"
    use.to_csv(scores_path, index=False)
    loadings.to_csv(load_path, index=False)

    meta = {
        "status": "unofficial_exploratory",
        "note": (
            "PC1 of z-scored Parks video-7 items (no body weight). "
            "Not a Parks FI; FI uses graded |SD| deficits vs sex-matched adult reference."
        ),
        "n_rows": int(len(use)),
        "n_dropped_nan": int(len(df) - len(use)),
        "features": FEATURE_COLS,
        "pc1_var_frac": float(var[0]),
        "pc2_var_frac": float(var[1]),
        "strata": strata,
    }
    (out_dir / "exploratory_parks7_pc_meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8"
    )

    # Facet: age_group rows × sex cols; color = genotype
    age = strata[2] if len(strata) > 2 else strata[-1]
    sex = strata[1] if len(strata) > 1 else strata[0]
    geno = strata[0]
    def _sort_levels(vals: pd.Series) -> list[str]:
        raw = list(vals.astype(str).unique())
        try:
            return [str(x) for x in sorted(raw, key=lambda z: float(z))]
        except ValueError:
            return sorted(raw)

    ages = _sort_levels(use[age])
    sexes = sorted(use[sex].astype(str).unique(), key=lambda s: (s.lower() != "male", s))
    genos = sorted(use[geno].astype(str).unique())

    fig, axes = plt.subplots(
        len(ages),
        len(sexes),
        figsize=(3.2 * max(len(sexes), 1), 2.8 * max(len(ages), 1)),
        sharex=True,
        sharey=True,
        squeeze=False,
    )
    # Stable genotype colors
    cmap = plt.get_cmap("tab10")
    colors = {g: cmap(i % 10) for i, g in enumerate(genos)}

    for i, a in enumerate(ages):
        for j, s in enumerate(sexes):
            ax = axes[i][j]
            sub = use[(use[age].astype(str) == a) & (use[sex].astype(str) == s)]
            data = [sub.loc[sub[geno].astype(str) == g, "pc1"].to_numpy() for g in genos]
            data = [d for d in data if len(d)]
            labels = [g for g in genos if len(sub.loc[sub[geno].astype(str) == g])]
            if data:
                parts = ax.violinplot(data, showmeans=True, showextrema=False)
                for body, g in zip(parts["bodies"], labels):
                    body.set_facecolor(colors[g])
                    body.set_alpha(0.7)
                ax.set_xticks(range(1, len(labels) + 1))
                ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=8)
            ax.set_title(f"{a} · {s} (n={len(sub)})", fontsize=9)
            if j == 0:
                ax.set_ylabel("PC1 (exploratory)")
            ax.axhline(0.0, color="0.6", lw=0.6, ls=":")

    fig.suptitle(
        f"Unofficial Parks video-7 PC1  ·  var={var[0]:.1%}  ·  n={len(use)}",
        fontsize=11,
    )
    fig.tight_layout()
    fig_path = out_dir / "exploratory_parks7_pc1_violins.png"
    fig.savefig(fig_path, dpi=150)
    plt.close(fig)

    # Loadings bar for interpretation
    fig2, ax2 = plt.subplots(figsize=(7, 3.5))
    order = np.argsort(np.abs(loadings["pc1_loading"].to_numpy()))[::-1]
    y = loadings.iloc[order]
    ax2.barh(y["feature"], y["pc1_loading"], color="0.35")
    ax2.axvline(0.0, color="0.5", lw=0.8)
    ax2.set_xlabel("PC1 loading (z-scored features)")
    ax2.set_title("Exploratory PC1 loadings (Parks video-7, no weight)")
    fig2.tight_layout()
    load_fig = out_dir / "exploratory_parks7_pc1_loadings.png"
    fig2.savefig(load_fig, dpi=150)
    plt.close(fig2)

    print(json.dumps(meta, indent=2), flush=True)
    print(f"wrote {scores_path}", flush=True)
    print(f"wrote {load_path}", flush=True)
    print(f"wrote {fig_path}", flush=True)
    print(f"wrote {load_fig}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
