"""Smoke: land ladder-D SA-TVM H5 into tracking/pose + OEM Analyze (Test1).

Uses existing pose-only DLC H5 from fixed-130 SLEAP boxes (or --dlc-h5).
Writes a *new* dated results file — never archival ehram_results.h5.

Seeds ``metadata/arena_info`` as radial_arm and ``task_data/radial_arm``
geometry from :data:`LEGACY_RAM_TEMPLATE` so QC draws the star overlay
(not the VAST circle) with a full hub+arms crop radius.

PowerShell (repo root)::

    uv run python ehram_sa_tvm_repose/scripts/smoke_land_analyze_test1.py
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from ehram_sa_tvm_repose.sa_tvm_parts import SA_TVM_BODYPARTS
from maze.controller.acquisition.h5_writer import compute_radial_arm_settings_payloads
from maze.controller.acquisition.radial_arm.config import RadialArmControllerConfig
from maze.controller.acquisition.radial_arm.legacy_template import (
    LEGACY_RAM_TEMPLATE,
    apply_legacy_template_config,
)
from maze.core.h5_layout import ensure_group, init_task_database
from maze.core.tasks import ARENA_TYPE_RADIAL_ARM
from maze.pipeline.db.trial_key import TrialKey
from maze.pipeline.db.trial_settings_io import (
    write_radial_arm_trial_settings,
    write_trial_settings,
)
from maze.pipeline.io.file_discovery import TrialManifest
from maze.pipeline.io.sleap_loader import TraceData
from maze.pipeline.persist_pose import trace_to_anatomical_arrays
from maze.pipeline.process_trial import process_trial
from maze.pipeline.tracking_io import (
    has_pose_tracking,
    pose_tracking_to_trace_data,
    read_pose_tracking,
    write_pose_tracking,
)


def _load_dlc_sa_tvm_h5(path: Path, *, fps: float) -> TraceData:
    df = pd.read_hdf(path)
    scorer = df.columns.get_level_values(0)[0]
    individuals = df.columns.get_level_values(1)
    ind = individuals[0]
    bodyparts = [bp for bp in SA_TVM_BODYPARTS if (scorer, ind, bp, "x") in df.columns]
    if not bodyparts:
        # Fall back to whatever bodyparts exist under this scorer/individual.
        bps = df.columns.get_level_values(2).unique().tolist()
        bodyparts = [str(b) for b in bps if str(b) != "likelihood"]
    t = len(df)
    traces: dict[str, dict[str, np.ndarray]] = {}
    for bp in bodyparts:
        x = df[(scorer, ind, bp, "x")].to_numpy(dtype=np.float64)
        y = df[(scorer, ind, bp, "y")].to_numpy(dtype=np.float64)
        lik = df[(scorer, ind, bp, "likelihood")].to_numpy(dtype=np.float32)
        traces[bp] = {
            "x": x,
            "y": y,
            "score": lik,
            "visible": np.isfinite(x) & np.isfinite(y) & (lik > 0),
        }
    return TraceData(
        traces=traces,
        node_names=list(bodyparts),
        n_frames=t,
        fps=float(fps),
        source_path=str(path),
    )


def _legacy_ram_payloads(*, exit_arm_index: int) -> tuple[dict, dict, dict]:
    """Trial/task attrs + geometry_payload from migrated EHRAM legacy template."""
    cfg = RadialArmControllerConfig()
    apply_legacy_template_config(cfg)
    return compute_radial_arm_settings_payloads(
        cfg,
        phase="train",
        run_mode="smoke",
        trial_start_frame=0,
        seek_to_frame=0,
        ram_exit_arm_index=int(exit_arm_index),
    )


def _seed_trial_group(
    db_path: Path,
    key: TrialKey,
    *,
    exit_arm_index: int,
    fps: float,
    video_path: Path,
) -> dict:
    """Create trial + file-level radial_arm arena + task_data geometry."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    init_task_database(
        db_path,
        arena_type=ARENA_TYPE_RADIAL_ARM,
        arena_description="EHRAM radial-arm (legacy template smoke)",
    )
    trial_attrs, task_attrs, geometry_payload = _legacy_ram_payloads(
        exit_arm_index=exit_arm_index
    )

    with h5py.File(db_path, "a") as h5:
        ensure_group(h5, key.path().lstrip("/"))
        meta = ensure_group(h5, "metadata")
        meta.attrs["smoke"] = "sa_tvm_test1_land_analyze"
        meta.attrs["created"] = date.today().isoformat()
        meta.attrs["ram_geometry_source"] = "LEGACY_RAM_TEMPLATE"

    write_trial_settings(
        db_path,
        key,
        arena_radius_px=float(trial_attrs["arena_radius_px"]),
        px_per_cm=float(trial_attrs["px_per_cm"]),
        arena_center_x_px=float(trial_attrs["arena_center_x_px"]),
        arena_center_y_px=float(trial_attrs["arena_center_y_px"]),
        stage="train",
        color="black",
        exit_number=int(trial_attrs["exit_number"]),
        exit_x=float(trial_attrs["exit_x"]),
        exit_y=float(trial_attrs["exit_y"]),
        exit_radius_px=float(trial_attrs["exit_radius_px"]),
        h5_fps=fps,
        seek_to_frame=0,
        trial_start_frame=0,
    )
    write_radial_arm_trial_settings(
        db_path,
        key,
        trial_attrs=trial_attrs,
        task_attrs=task_attrs,
        geometry_payload=geometry_payload,
    )
    with h5py.File(db_path, "a") as h5:
        g = h5[key.path().lstrip("/")]
        g.attrs["video_path"] = str(video_path)
        g.attrs["arena_type"] = ARENA_TYPE_RADIAL_ARM
        g.attrs["exit_arm_index"] = int(exit_arm_index)

    return {
        "arena_radius_px": float(trial_attrs["arena_radius_px"]),
        "px_per_cm": float(trial_attrs["px_per_cm"]),
        "center_x": float(trial_attrs["arena_center_x_px"]),
        "center_y": float(trial_attrs["arena_center_y_px"]),
        "exit_number": int(trial_attrs["exit_number"]),
        "exit_x": float(trial_attrs["exit_x"]),
        "exit_y": float(trial_attrs["exit_y"]),
        "exit_radius_px": float(trial_attrs["exit_radius_px"]),
        "n_regions": len(geometry_payload.get("template_regions_cm") or {}),
        "legacy_px_per_cm": float(LEGACY_RAM_TEMPLATE.px_per_cm),
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--dlc-h5",
        type=Path,
        default=_REPO
        / "ehram_sa_tvm_repose/out/sleap_bbox/fixed130_test1/finetune"
        / "Test1_masked_noholes_superanimal_topviewmouse_snapshot-best-050_sleap_bbox_finetune.h5",
    )
    p.add_argument(
        "--video",
        type=Path,
        default=Path(
            r"C:\Users\d0harv3y\Desktop\ehram\IMPRESS_ehram_standard format"
            r"\EHRAM Cohort 1 DARPA videos\Test 1.mp4"
        ),
    )
    p.add_argument(
        "--out-h5",
        type=Path,
        default=_REPO / "outputs" / f"ehram_results_sa_tvm_{date.today().strftime('%Y%m%d')}_smoke_test1.h5",
    )
    p.add_argument("--animal-id", type=str, default="smoke_test1")
    p.add_argument("--session", type=str, default="S01")
    p.add_argument("--trial", type=str, default="T01")
    p.add_argument("--fps", type=float, default=30.0)
    p.add_argument(
        "--exit-arm-index",
        type=int,
        default=4,
        help="0..7 OEM arm index (default 4 → exit_number 5)",
    )
    p.add_argument("--overwrite-pose", action="store_true")
    p.add_argument("--skip-analyze", action="store_true")
    args = p.parse_args()

    dlc_h5 = args.dlc_h5.resolve()
    if not dlc_h5.is_file():
        raise FileNotFoundError(f"missing DLC pose H5: {dlc_h5}")

    key = TrialKey(args.animal_id, args.session, args.trial)
    out_h5 = args.out_h5.resolve()
    exit_arm_index = max(0, min(7, int(args.exit_arm_index)))

    print(f"out_h5={out_h5}", flush=True)
    geom = _seed_trial_group(
        out_h5,
        key,
        exit_arm_index=exit_arm_index,
        fps=args.fps,
        video_path=args.video.resolve(),
    )
    print(
        f"seeded RAM arena_info + geometry: arena_radius_px={geom['arena_radius_px']:.1f} "
        f"n_regions={geom['n_regions']} exit_number={geom['exit_number']} "
        f"exit=({geom['exit_x']:.1f},{geom['exit_y']:.1f})",
        flush=True,
    )

    trace = _load_dlc_sa_tvm_h5(dlc_h5, fps=args.fps)
    print(
        f"loaded DLC pose frames={trace.n_frames} nodes={len(trace.node_names)} "
        f"has_head_midpoint={'head_midpoint' in trace.traces}",
        flush=True,
    )

    with h5py.File(out_h5, "a") as h5:
        g_trial = h5[key.path().lstrip("/")]
        if has_pose_tracking(g_trial) and not args.overwrite_pose:
            print("tracking/pose already present; use --overwrite-pose to replace", flush=True)
        else:
            frame_index, x, y, score, valid = trace_to_anatomical_arrays(trace)
            write_pose_tracking(
                g_trial,
                frame_index=frame_index,
                x=x,
                y=y,
                score=score,
                valid=valid,
                node_names=tuple(trace.node_names),
                pose_source="superanimal_topviewmouse",
                fps=args.fps,
                pose_model_path=str(
                    _REPO / "inputs/models/sa_tvm_ladder_d/snapshot-best-050.pt"
                ),
                h5=h5,
            )
            print("wrote tracking/pose pose_source=superanimal_topviewmouse", flush=True)

    pose = None
    with h5py.File(out_h5, "r") as h5:
        pose = read_pose_tracking(h5[key.path().lstrip("/")])
    assert pose is not None
    # Spot QC on landed pose
    td = pose_tracking_to_trace_data(pose)
    hm = td.traces.get("head_midpoint")
    if hm is not None:
        frac = float(np.mean(np.asarray(hm["score"]) >= 0.5))
        print(f"landed head_midpoint score>=0.5 fraction={frac:.3f}", flush=True)

    if args.skip_analyze:
        print("skip analyze", flush=True)
        return 0

    manifest = TrialManifest(
        animal_id=key.animal_id,
        session=key.session,
        trial=key.trial,
        input_h5_path=out_h5,
        video_path=args.video if args.video.is_file() else None,
        sleap_path=None,
    )
    ok = process_trial(manifest, db_path=out_h5, generate_qc=True, quiet=False)
    print(f"process_trial ok={ok}", flush=True)

    with h5py.File(out_h5, "r") as h5:
        g = h5[key.path().lstrip("/")]
        primary = g.attrs.get("primary_trajectory", b"")
        if isinstance(primary, bytes):
            primary = primary.decode()
        print(f"primary_trajectory={primary!r}", flush=True)
        print(f"groups={list(g.keys())}", flush=True)
        if "ambulation_metrics" in g:
            print(f"ambulation={list(g['ambulation_metrics'].keys())}", flush=True)
        elif "ambulation metrics" in g:
            print(f"ambulation(legacy)={list(g['ambulation metrics'].keys())}", flush=True)
        arena = h5["metadata"]["arena_info"].attrs.get("type", b"")
        if isinstance(arena, bytes):
            arena = arena.decode()
        print(f"metadata/arena_info.type={arena!r}", flush=True)
        has_ram = "task_data" in g and "radial_arm" in g["task_data"]
        print(f"task_data/radial_arm present={has_ram}", flush=True)
        if "qc_images" in g:
            print(f"qc_images={list(g['qc_images'].keys())}", flush=True)

    summary = {
        "out_h5": str(out_h5),
        "trial": key.path(),
        "dlc_h5": str(dlc_h5),
        "process_ok": bool(ok),
        "n_frames": int(trace.n_frames),
        "n_nodes": len(trace.node_names),
        "arena_type": ARENA_TYPE_RADIAL_ARM,
        "arena_radius_px": geom["arena_radius_px"],
        "exit_arm_index": exit_arm_index,
        "ram_geometry_source": "LEGACY_RAM_TEMPLATE",
    }
    summary_path = out_h5.with_suffix(".smoke.json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"summary -> {summary_path}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
