"""Land SA-TVM 27-node pose H5s into a dated OEM HDF5, optionally Analyze, export kpMS CSV.

Writes a **new dated** HDF5 (refuses archival ``ehram_results.h5``).
Separate dated H5s for **rat** and **mouse** (different pixel scale, body size, fps).

Rat (land + Analyze + manifest CSV)::

    .venv\\Scripts\\python.exe ehram_sa_tvm_repose/scripts/land_and_analyze_ehram.py `
      --species rat `
      --pose-root "C:\\Users\\d0harv3y\\Desktop\\ehram\\IMPRESS_ehram_standard format\\batch_pose" `
      --video-root "C:\\Users\\d0harv3y\\Desktop\\ehram\\IMPRESS_ehram_standard format" `
      --trial-ns inputs/trial_ns.csv `
      --out-h5 outputs/ehram_rat_sa_tvm_smoke.h5 `
      --limit 3

Mouse (land + metadata from EHRAM_manifest.csv + kpMS manifest CSV)::

    .venv\\Scripts\\python.exe ehram_sa_tvm_repose/scripts/land_and_analyze_ehram.py `
      --species mouse `
      --mouse-manifest "C:\\Users\\d0harv3y\\Desktop\\ehram\\EHRAM_KesnerLab_Vids_for_DOH\\EHRAM_manifest.csv" `
      --cohort Coh4=ehram_sa_tvm_repose/out/batch_pose_kesner_mouse `
      --out-h5 outputs/ehram_mouse_sa_tvm_smoke.h5 `
      --limit 3
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import cv2
import h5py
import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from ehram_sa_tvm_repose.sa_tvm_parts import SA_TVM_BODYPARTS
from maze.controller.acquisition.h5_writer import compute_radial_arm_settings_payloads
from maze.controller.acquisition.radial_arm.config import (
    RadialArmControllerConfig,
    sync_ram_px_per_cm,
)
from maze.controller.acquisition.radial_arm.legacy_template import apply_legacy_template_config
from maze.core.h5_layout import ensure_group, init_task_database
from maze.core.tasks import ARENA_TYPE_RADIAL_ARM
from maze.pipeline.db import init_database, write_animal_label
from maze.pipeline.db.trial_key import TrialKey
from maze.pipeline.db.trial_settings_io import (
    write_radial_arm_trial_settings,
    write_trial_settings,
)
from maze.pipeline.io.file_discovery import (
    MANIFEST_CSV_FIELDNAMES,
    TrialManifest,
    trial_manifest_csv_row_values,
)
from maze.pipeline.io.sleap_loader import TraceData
from maze.pipeline.persist_pose import trace_to_anatomical_arrays
from maze.pipeline.process_trial import process_trial
from maze.pipeline.sources.legacy_ehram import (
    LegacyRamSidecarRow,
    build_trial_ns_index,
    load_trial_ns_rows,
)
from maze.pipeline.tracking_io import has_pose_tracking, write_pose_tracking

_FLIR_RE = re.compile(
    r"videoFLIR_(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}_\d{2}_\d{2})_(?P<animal>[A-Za-z0-9]+)_trial(?P<trial>\d+)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class MouseAnimalMeta:
    cohort: str
    cage: str
    animal_letter: str
    sex: str | None
    condition: str | None
    escape_arm_0based: int | None
    kesner_escape_arm_1based: int | None
    notes: str


@dataclass(frozen=True)
class LandItem:
    animal_id: str
    session: str
    trial: str
    pose_h5: Path
    video_path: Path | None
    fps: float
    cohort: str | None
    sex: str | None
    condition: str | None
    escape_arm_0based: int | None
    timestamp: datetime | None
    pose_model_label: str
    is_habituation: bool = False
    cage: str | None = None
    notes: str | None = None
    kesner_escape_arm_1based: int | None = None


def kesner_arm_1based_to_oem_0based(arm_1based: int) -> int:
    """Convert Kesner-lab 1..8 (West/9 o'clock = 1, CW) to OEM 0..7 (North/12 o'clock = 0, CW)."""
    return (int(arm_1based) - 1 + 6) % 8


def apply_kesner_mouse_template_config(cfg: RadialArmControllerConfig) -> None:
    """Global calibrated RAM template for Kesner-lab 1440x1080 mouse EHRAM videos.

    Tight hub fit to the 50.0 cm physical mouse hub (apothem = 244.2 px -> global
    ``px_per_cm = 9.7680`` fitted across Coh1, Coh2, and Coh4). Arm length/hole
    inset match image-plane projection; arm width (13.5 cm vs ~8.3 cm floor) and
    hole radius (2.4 cm vs ~1.8 cm hole) include rotation-tolerance padding like
    the rat ``LEGACY_RAM_TEMPLATE``.
    """
    t = cfg.radial_arm.template
    t.center_midedge_to_midedge_cm = 50.0
    t.arm_length_cm = 29.0
    t.arm_width_cm = 13.5
    t.arm_split_cm = 14.5
    t.hole_radius_cm = 2.4
    t.hole_inset_from_arm_end_cm = 2.6

    c = cfg.radial_arm.calibration
    c.template_center_x_px = 787.3
    c.template_center_y_px = 548.2
    c.template_rotation_deg = 4.44
    c.apothem_px = 244.2
    sync_ram_px_per_cm(cfg.radial_arm)


def _normalize_cohort_key(raw: str) -> str:
    s = raw.strip()
    m = re.match(r"^(?:coh(?:ort)?|c)?\s*0*(\d+)$", s, re.IGNORECASE)
    if m:
        return f"Coh{int(m.group(1))}"
    return s


def load_mouse_manifest(csv_path: Path) -> dict[tuple[str, str], MouseAnimalMeta]:
    """Load KesnerLab ``EHRAM_manifest.csv`` keyed by ``(Coh<N>, ANIMAL_LETTER)``."""
    out: dict[tuple[str, str], MouseAnimalMeta] = {}
    last_cage: dict[str, str] = {}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            raw_coh = (row.get("Cohort") or "").strip()
            raw_aid = (row.get("Animal ID") or "").strip().upper()
            if not raw_coh or not raw_aid:
                continue
            coh = _normalize_cohort_key(raw_coh)
            cage = (row.get("Cage") or "").strip()
            if cage:
                last_cage[coh] = cage
            else:
                cage = last_cage.get(coh, "")
            sex = (row.get("Sex") or "").strip().upper() or None
            condition = (row.get("Condition") or "").strip().upper() or None
            raw_arm = (row.get("Escape Arm") or "").strip()
            escape_0: int | None = None
            kesner_1: int | None = None
            if raw_arm.isdigit():
                arm_val = int(raw_arm)
                if 1 <= arm_val <= 8:
                    kesner_1 = arm_val
                    escape_0 = kesner_arm_1based_to_oem_0based(arm_val)
            notes = (row.get("Notes:") or row.get("Notes") or "").strip()
            out[(coh, raw_aid)] = MouseAnimalMeta(
                cohort=coh,
                cage=cage,
                animal_letter=raw_aid,
                sex=sex,
                condition=condition,
                escape_arm_0based=escape_0,
                kesner_escape_arm_1based=kesner_1,
                notes=notes,
            )
    return out


def _probe_video_fps(video_path: Path | None, default_fps: float) -> float:
    if video_path is None or not video_path.is_file():
        return float(default_fps)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return float(default_fps)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    cap.release()
    return fps if fps > 1.0 else float(default_fps)


def _load_dlc_sa_tvm_h5(path: Path, *, fps: float) -> TraceData:
    df = pd.read_hdf(path)
    scorer = df.columns.get_level_values(0)[0]
    ind = df.columns.get_level_values(1)[0]
    bodyparts = [bp for bp in SA_TVM_BODYPARTS if (scorer, ind, bp, "x") in df.columns]
    if not bodyparts:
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


def _normalize_mouse_session(folder_name: str) -> tuple[str, bool]:
    """Return ``(canonical_session, is_habituation)`` for KesnerLab folder names."""
    raw = folder_name.strip().lower()
    raw = raw.replace("traininig", "training").replace("habtuation", "habituation")
    if raw in ("hab", "habituation"):
        return "hab", True
    if raw in ("training 1", "training_1", "train 1", "train_1", "train-1"):
        return "train-1", False
    if raw in ("training 2", "training_2", "train 2", "train_2", "train-2"):
        return "train-2", False
    if raw in ("training 3", "training_3", "train 3", "train_3", "train-3"):
        return "train-3", False
    if raw in ("recovery", "recov"):
        return "RECOV", False
    if raw == "sd":
        return "SD", False
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", folder_name.strip()).strip("-")
    return (slug or "session"), False


def _parse_mouse_stem(stem: str) -> tuple[str, str, datetime | None] | None:
    """Return ``(animal_letter, Txx, timestamp)`` or ``None`` if unparsed."""
    m = _FLIR_RE.search(stem)
    if not m:
        return None
    animal = m.group("animal").upper()
    trial = f"T{int(m.group('trial')):02d}"
    ts_raw = m.group("ts")
    ts_iso = ts_raw[:11] + ts_raw[11:].replace("_", ":")
    try:
        ts = datetime.fromisoformat(ts_iso)
    except ValueError:
        ts = None
    return animal, trial, ts


def _video_from_bboxes_json(stem_dir: Path) -> Path | None:
    meta_json = stem_dir / "bboxes.json"
    if not meta_json.is_file():
        return None
    try:
        meta = json.loads(meta_json.read_text(encoding="utf-8"))
        v = meta.get("video")
        if v and Path(v).is_file():
            return Path(v)
    except (OSError, ValueError):
        pass
    return None


def _discover_rat_items(
    pose_root: Path,
    *,
    trial_ns_path: Path,
    video_root: Path | None,
    pose_subdir: str,
    default_fps: float,
) -> tuple[list[LandItem], list[str], list[str]]:
    rows = load_trial_ns_rows(trial_ns_path)
    idx: dict[tuple[str, str], LegacyRamSidecarRow] = build_trial_ns_index(rows)
    items: list[LandItem] = []
    unmatched_h5: list[str] = []
    matched_keys: set[tuple[str, str]] = set()

    for h5 in sorted(pose_root.rglob(f"{pose_subdir}/*_{pose_subdir}.h5")):
        stem_dir = h5.parent.parent
        stem = stem_dir.name
        parent_dir = stem_dir.parent.name
        lookup = (parent_dir.casefold(), f"{stem}.mp4".casefold())
        row = idx.get(lookup)
        if row is None:
            unmatched_h5.append(f"{parent_dir}/{stem}")
            continue
        matched_keys.add(lookup)
        video_path: Path | None = None
        if video_root is not None:
            cand = video_root / row.parent_directory / row.file_name
            if cand.is_file():
                video_path = cand
        if video_path is None:
            video_path = _video_from_bboxes_json(stem_dir)
        fps = _probe_video_fps(video_path, default_fps)
        cohort = row.parent_directory
        # inputs/trial_ns.csv stores 0-based escape_arm (0..7)
        escape_0 = max(0, min(7, int(row.escape_arm)))
        items.append(
            LandItem(
                animal_id=row.animal_id,
                session=row.session_key,
                trial=row.trial_key,
                pose_h5=h5,
                video_path=video_path,
                fps=fps,
                cohort=cohort,
                sex=row.sex or None,
                condition=row.condition or None,
                escape_arm_0based=escape_0,
                timestamp=row.start_datetime,
                pose_model_label=f"sa_tvm_{pose_subdir}",
                is_habituation=row.session_key.lower().startswith("hab"),
            )
        )

    missing_from_pose = [
        f"{r.parent_directory}/{r.file_name} ({r.animal_id}/{r.session_key}/{r.trial_key})"
        for r in rows
        if (r.parent_directory.casefold(), r.file_name.casefold()) not in matched_keys
    ]
    return items, unmatched_h5, missing_from_pose


def _discover_mouse_items(
    cohorts: list[tuple[str, Path]],
    *,
    mouse_meta: dict[tuple[str, str], MouseAnimalMeta],
    video_root: Path | None,
    pose_subdir: str,
    default_fps: float,
) -> tuple[list[LandItem], list[str]]:
    items: list[LandItem] = []
    unmatched_h5: list[str] = []
    seen_keys: set[tuple[str, str, str]] = set()
    for raw_cohort_id, pose_root in cohorts:
        cohort_id = _normalize_cohort_key(raw_cohort_id)
        for h5 in sorted(pose_root.rglob(f"{pose_subdir}/*_{pose_subdir}.h5")):
            rel = h5.relative_to(pose_root)
            if any(part.lower() == "bork" for part in rel.parts):
                continue
            stem_dir = h5.parent.parent
            stem = stem_dir.name
            # Top-level folder under cohort pose root is always the session folder
            # (handles both flat Recovery/<stem>/ and nested Recovery/Animal A/<stem>/).
            rel_stem_parent = stem_dir.parent.relative_to(pose_root)
            session_folder = rel_stem_parent.parts[0] if rel_stem_parent.parts else stem_dir.parent.name
            session, is_hab = _normalize_mouse_session(session_folder)
            parsed = _parse_mouse_stem(stem)
            if parsed is None:
                unmatched_h5.append(f"{cohort_id}/{rel_stem_parent.as_posix()}/{stem}")
                continue
            animal_letter, trial, ts = parsed
            animal_id = f"{cohort_id}_{animal_letter}"

            key_t = (animal_id, session, trial)
            if key_t in seen_keys:
                suffix = 2
                while (animal_id, session, f"{trial}_{suffix}") in seen_keys:
                    suffix += 1
                trial = f"{trial}_{suffix}"
                key_t = (animal_id, session, trial)
            seen_keys.add(key_t)

            meta = mouse_meta.get((cohort_id, animal_letter))
            video_path = _video_from_bboxes_json(stem_dir)
            if video_path is None and video_root is not None:
                for cand in (
                    video_root / cohort_id / rel_stem_parent / f"{stem}.mp4",
                    video_root / rel_stem_parent / f"{stem}.mp4",
                ):
                    if cand.is_file():
                        video_path = cand
                        break
            fps = _probe_video_fps(video_path, default_fps)
            items.append(
                LandItem(
                    animal_id=animal_id,
                    session=session,
                    trial=trial,
                    pose_h5=h5,
                    video_path=video_path,
                    fps=fps,
                    cohort=cohort_id,
                    sex=meta.sex if meta else None,
                    condition=meta.condition if meta else None,
                    escape_arm_0based=meta.escape_arm_0based if meta else None,
                    timestamp=ts,
                    pose_model_label=f"sa_tvm_{pose_subdir}",
                    is_habituation=is_hab,
                    cage=meta.cage if meta and meta.cage else None,
                    notes=meta.notes if meta and meta.notes else None,
                    kesner_escape_arm_1based=meta.kesner_escape_arm_1based if meta else None,
                )
            )
    return items, unmatched_h5


def _seed_rat_trial_settings(db_path: Path, key: TrialKey, item: LandItem) -> None:
    exit_idx = max(0, min(7, int(item.escape_arm_0based if item.escape_arm_0based is not None else 0)))

    cfg = RadialArmControllerConfig()
    apply_legacy_template_config(cfg)
    cfg.radial_arm.exit_arm_index = exit_idx
    trial_attrs, task_attrs, geometry_payload = compute_radial_arm_settings_payloads(
        cfg,
        timestamp=item.timestamp.isoformat() if item.timestamp else None,
        phase=item.session,
        run_mode="continuous",
        trial_start_frame=0,
        seek_to_frame=0,
        ram_exit_arm_index=exit_idx,
    )
    with h5py.File(db_path, "a") as h5:
        ensure_group(h5, key.path().lstrip("/"))

    write_trial_settings(
        db_path,
        key,
        arena_radius_px=float(trial_attrs["arena_radius_px"]),
        px_per_cm=float(trial_attrs["px_per_cm"]),
        arena_center_x_px=float(trial_attrs["arena_center_x_px"]),
        arena_center_y_px=float(trial_attrs["arena_center_y_px"]),
        stage=item.session,
        color="black",
        exit_number=int(trial_attrs["exit_number"]),
        exit_x=float(trial_attrs["exit_x"]),
        exit_y=float(trial_attrs["exit_y"]),
        exit_radius_px=float(trial_attrs["exit_radius_px"]),
        h5_fps=item.fps,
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
        if item.video_path is not None:
            g.attrs["video_path"] = str(item.video_path)
        g.attrs["arena_type"] = ARENA_TYPE_RADIAL_ARM
        g.attrs["exit_arm_index"] = int(exit_idx)
        g.attrs["escape_arm"] = int(exit_idx)
        g.attrs["fps"] = float(item.fps)


def _seed_mouse_pose_group(db_path: Path, key: TrialKey, item: LandItem) -> None:
    with h5py.File(db_path, "a") as h5:
        g = ensure_group(h5, key.path().lstrip("/"))
        if item.video_path is not None:
            g.attrs["video_path"] = str(item.video_path)
        g.attrs["arena_type"] = ARENA_TYPE_RADIAL_ARM
        g.attrs["species"] = "mouse"
        g.attrs["fps"] = float(item.fps)
        g.attrs["is_habituation"] = bool(item.is_habituation)
        if item.cohort:
            g.attrs["cohort"] = item.cohort
        if item.cage:
            g.attrs["cage"] = item.cage
        if item.escape_arm_0based is not None:
            g.attrs["exit_arm_index"] = int(item.escape_arm_0based)
            g.attrs["escape_arm"] = int(item.escape_arm_0based)
            g.attrs["exit_number"] = int(item.escape_arm_0based) + 1
        if item.kesner_escape_arm_1based is not None:
            g.attrs["kesner_escape_arm"] = int(item.kesner_escape_arm_1based)
        if item.notes:
            g.attrs["manifest_notes"] = item.notes


def _seed_mouse_trial_settings(db_path: Path, key: TrialKey, item: LandItem) -> None:
    """Seed calibrated global Kesner mouse RAM settings for non-habituation trials."""
    exit_idx = max(0, min(7, int(item.escape_arm_0based if item.escape_arm_0based is not None else 0)))

    cfg = RadialArmControllerConfig()
    apply_kesner_mouse_template_config(cfg)
    cfg.radial_arm.exit_arm_index = exit_idx
    trial_attrs, task_attrs, geometry_payload = compute_radial_arm_settings_payloads(
        cfg,
        timestamp=item.timestamp.isoformat() if item.timestamp else None,
        phase=item.session,
        run_mode="continuous",
        trial_start_frame=0,
        seek_to_frame=0,
        ram_exit_arm_index=exit_idx,
    )
    with h5py.File(db_path, "a") as h5:
        ensure_group(h5, key.path().lstrip("/"))

    write_trial_settings(
        db_path,
        key,
        arena_radius_px=float(trial_attrs["arena_radius_px"]),
        px_per_cm=float(trial_attrs["px_per_cm"]),
        arena_center_x_px=float(trial_attrs["arena_center_x_px"]),
        arena_center_y_px=float(trial_attrs["arena_center_y_px"]),
        stage=item.session,
        color="black",
        exit_number=int(trial_attrs["exit_number"]),
        exit_x=float(trial_attrs["exit_x"]),
        exit_y=float(trial_attrs["exit_y"]),
        exit_radius_px=float(trial_attrs["exit_radius_px"]),
        h5_fps=item.fps,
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
    _seed_mouse_pose_group(db_path, key, item)


def _parse_cohort_specs(specs: list[str], pose_root: Path | None, cohort_id: str) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    for spec in specs:
        if "=" not in spec:
            raise ValueError(f"--cohort must be NAME=PATH, got {spec!r}")
        name, raw_path = spec.split("=", 1)
        out.append((name.strip(), Path(raw_path.strip()).resolve()))
    if not out and pose_root is not None:
        out.append((cohort_id, pose_root.resolve()))
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--species", choices=("rat", "mouse"), required=True)
    p.add_argument("--pose-root", type=Path, default=None)
    p.add_argument(
        "--cohort",
        action="append",
        default=[],
        help="Mouse multi-cohort input: NAME=POSE_ROOT (repeatable, e.g. --cohort Coh1=... --cohort Coh2=...)",
    )
    p.add_argument("--cohort-id", type=str, default="Coh4", help="Default cohort prefix for mouse --pose-root")
    p.add_argument("--video-root", type=Path, default=None)
    p.add_argument("--trial-ns", type=Path, default=_REPO / "inputs" / "trial_ns.csv")
    p.add_argument(
        "--mouse-manifest",
        type=Path,
        default=None,
        help="KesnerLab EHRAM_manifest.csv (Cohort, Cage, Animal ID, Sex, Condition, Escape Arm, Notes)",
    )
    p.add_argument(
        "--pose-subdir",
        type=str,
        default=None,
        help="Pose subfolder under each stem (default: finetune for rat, stock for mouse)",
    )
    p.add_argument("--default-fps", type=float, default=None)
    p.add_argument("--out-h5", type=Path, required=True)
    p.add_argument(
        "--manifest-csv",
        type=Path,
        default=None,
        help="Output kpMS-ready manifest CSV (default: <out-h5>.manifest.csv)",
    )
    p.add_argument("--analyze", dest="analyze", action="store_true", default=None)
    p.add_argument("--skip-analyze", dest="analyze", action="store_false")
    p.add_argument("--no-qc", action="store_true", help="Skip QC PNG render during Analyze")
    p.add_argument("--overwrite-pose", action="store_true")
    p.add_argument("--overwrite-analyze", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    out_h5 = args.out_h5.resolve()
    if out_h5.name.lower() == "ehram_results.h5":
        print(
            "Refusing to write to archival basename 'ehram_results.h5'. " "Use a dated filename (e.g. ehram_rat_sa_tvm_YYYYMMDD.h5).",
            file=sys.stderr,
        )
        return 2

    pose_subdir = args.pose_subdir or ("finetune" if args.species == "rat" else "stock")
    default_fps = args.default_fps if args.default_fps is not None else (29.22 if args.species == "rat" else 20.0)
    run_analyze = True if args.analyze is None else bool(args.analyze)

    unmatched_h5: list[str] = []
    missing_from_pose: list[str] = []
    if args.species == "rat":
        if args.pose_root is None:
            print("--pose-root is required for --species rat", file=sys.stderr)
            return 2
        items, unmatched_h5, missing_from_pose = _discover_rat_items(
            args.pose_root.resolve(),
            trial_ns_path=args.trial_ns.resolve(),
            video_root=args.video_root.resolve() if args.video_root else None,
            pose_subdir=pose_subdir,
            default_fps=default_fps,
        )
    else:
        cohorts = _parse_cohort_specs(args.cohort, args.pose_root, args.cohort_id)
        if not cohorts:
            print("Provide --pose-root or at least one --cohort NAME=PATH for --species mouse", file=sys.stderr)
            return 2
        mouse_meta: dict[tuple[str, str], MouseAnimalMeta] = {}
        if args.mouse_manifest is not None:
            mouse_meta = load_mouse_manifest(args.mouse_manifest.resolve())
        items, unmatched_h5 = _discover_mouse_items(
            cohorts,
            mouse_meta=mouse_meta,
            video_root=args.video_root.resolve() if args.video_root else None,
            pose_subdir=pose_subdir,
            default_fps=default_fps,
        )

    print(
        f"species={args.species} discovered={len(items)} unmatched_pose_h5={len(unmatched_h5)} " f"missing_csv_rows={len(missing_from_pose)} analyze={run_analyze}",
        flush=True,
    )
    if args.limit > 0:
        items = items[: args.limit]
        print(f"applying --limit {args.limit} -> {len(items)} items", flush=True)

    if args.dry_run:
        for it in items[:20]:
            print(f"  {it.animal_id}/{it.session}/{it.trial}  sex={it.sex} cond={it.condition} " f"arm0={it.escape_arm_0based} hab={it.is_habituation} fps={it.fps:.2f}")
        return 0

    if not items:
        print("no items to land", file=sys.stderr)
        return 2

    out_h5.parent.mkdir(parents=True, exist_ok=True)
    if not out_h5.exists() or out_h5.stat().st_size == 0:
        init_task_database(
            out_h5,
            arena_type=ARENA_TYPE_RADIAL_ARM,
            arena_description=f"EHRAM {args.species} SA-TVM ({date.today().isoformat()})",
        )
    init_database(out_h5)
    with h5py.File(out_h5, "a") as h5:
        meta_grp = ensure_group(h5, "metadata")
        meta_grp.attrs["species"] = args.species
        meta_grp.attrs["created_utc"] = datetime.now(timezone.utc).isoformat()
        meta_grp.attrs["pose_source"] = "superanimal_topviewmouse"

    manifest_csv = args.manifest_csv.resolve() if args.manifest_csv else out_h5.with_suffix(".manifest.csv")

    n_pose_written = n_pose_skip = n_analyze_ok = n_analyze_skip = n_analyze_err = 0
    seen_animals: set[str] = set()
    manifests: list[TrialManifest] = []

    for i, item in enumerate(items, 1):
        key = TrialKey(item.animal_id, item.session, item.trial)
        if args.species == "rat":
            _seed_rat_trial_settings(out_h5, key, item)
        elif run_analyze and not item.is_habituation:
            _seed_mouse_trial_settings(out_h5, key, item)
        else:
            _seed_mouse_pose_group(out_h5, key, item)

        if item.animal_id not in seen_animals:
            seen_animals.add(item.animal_id)
            if item.sex or item.condition or item.notes:
                write_animal_label(
                    out_h5,
                    item.animal_id,
                    sex=item.sex,
                    condition=item.condition,
                    notes=item.notes,
                )

        # Land tracking/pose
        with h5py.File(out_h5, "a") as h5:
            g_trial = h5[key.path().lstrip("/")]
            already_pose = has_pose_tracking(g_trial)
            if already_pose and not args.overwrite_pose:
                n_pose_skip += 1
                n_frames_landed = int(g_trial["tracking"]["pose"]["frame_index"].shape[0])
            else:
                trace = _load_dlc_sa_tvm_h5(item.pose_h5, fps=item.fps)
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
                    fps=item.fps,
                    pose_model_path=item.pose_model_label,
                    h5=h5,
                )
                n_pose_written += 1
                n_frames_landed = int(trace.n_frames)

        # Build TrialManifest (original_session=None so m.h5_session == m.session!)
        exit_num_1based = (item.escape_arm_0based + 1) if item.escape_arm_0based is not None else None
        manifest = TrialManifest(
            animal_id=key.animal_id,
            session=key.session,
            trial=key.trial,
            input_h5_path=out_h5,
            video_path=item.video_path,
            sleap_path=None,
            is_habituation=item.is_habituation,
            original_session=None,
            timestamp=item.timestamp,
            h5_n_frames=n_frames_landed,
            video_n_frames=n_frames_landed,
            cohort=item.cohort,
            sex=item.sex,
            condition=item.condition,
            has_tracking_pose=True,
            exit_number=exit_num_1based,
        )

        if run_analyze and not item.is_habituation:
            with h5py.File(out_h5, "r") as h5:
                already_analyzed = "ambulation_metrics" in h5[key.path().lstrip("/")]
            if already_analyzed and not args.overwrite_analyze:
                n_analyze_skip += 1
            else:
                ok = process_trial(
                    manifest,
                    db_path=out_h5,
                    generate_qc=not args.no_qc,
                    quiet=True,
                )
                if ok:
                    n_analyze_ok += 1
                else:
                    n_analyze_err += 1
                    print(f"  WARN analyze failed: {key.path()}", flush=True)
        elif run_analyze and item.is_habituation:
            # Habituation trials stay pose-only per protocol
            n_analyze_skip += 1

        manifests.append(manifest)
        if i % 25 == 0 or i == len(items):
            print(
                f"[{i}/{len(items)}] pose_w={n_pose_written} pose_s={n_pose_skip} " f"an_ok={n_analyze_ok} an_s={n_analyze_skip} an_err={n_analyze_err}",
                flush=True,
            )

    manifest_csv.parent.mkdir(parents=True, exist_ok=True)
    with manifest_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(MANIFEST_CSV_FIELDNAMES)
        for m in manifests:
            w.writerow(trial_manifest_csv_row_values(m))

    if unmatched_h5:
        out_h5.with_suffix(".unmatched_pose.txt").write_text(
            "\n".join(unmatched_h5) + "\n",
            encoding="utf-8",
        )
    if missing_from_pose:
        out_h5.with_suffix(".missing_pose.txt").write_text(
            "\n".join(missing_from_pose) + "\n",
            encoding="utf-8",
        )

    summary = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "species": args.species,
        "out_h5": str(out_h5),
        "manifest_csv": str(manifest_csv),
        "n_items": len(items),
        "n_pose_written": n_pose_written,
        "n_pose_skip": n_pose_skip,
        "analyze_enabled": run_analyze,
        "n_analyze_ok": n_analyze_ok,
        "n_analyze_skip": n_analyze_skip,
        "n_analyze_err": n_analyze_err,
        "n_unmatched_pose_h5": len(unmatched_h5),
        "n_missing_csv_rows": len(missing_from_pose),
    }
    summary_path = out_h5.with_suffix(".land_summary.json")
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    return 0 if n_analyze_err == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
