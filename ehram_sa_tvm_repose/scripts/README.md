# `ehram_sa_tvm_repose` scripts

Pilot / handoff helpers. Prefer paths relative to the OEM repo root. Weights:
`inputs/models/sa_tvm_ladder_d/` (not `out/`).

## Day-1 handoff (other machine)

| Script | Env | Role |
|--------|-----|------|
| `mask_ehram_video.py` | OEM `uv` | Optional hub+arms mask → mp4 |
| `export_sleap_bboxes.py` | OEM `uv` | SLEAP → fixed-n `bboxes.npz` (rat default **130**; rat fallback when `.slp` exists) |
| `smoke_sleap_bbox_pose.py` | **DLC** venv | Pose-only SA-TVM with `bboxes.npz` + ladder-D checkpoint (one video) |
| `batch_sleap_bbox_pose.py` | OEM then DLC | Discover video/`.slp` pairs → boxes (`--step boxes`) then ladder-D pose (`--step pose`) |
| `select_detector_label_frames.py` → `label_yolo_boxes.py` → `build_yolo_dataset.py` → `train_yolo_detector.py` | OEM + `--extra yolo` | Mouse / no-SLEAP **YOLO** box spike |
| `export_yolo_bboxes.py` / `batch_yolo_bboxes.py` | OEM + `--extra yolo` | YOLO → natural `bboxes.npz` (default `--box-mode natural`, streamed inference) |
| `batch_bbox_pose.py` | **DLC** venv | Any `bboxes.npz` tree → SA-TVM pose (`--mode stock` for mouse, `--mode finetune` for rat; default `--min-box-side 24`) |
| `land_and_analyze_ehram.py` | OEM `uv` | Land SA-TVM pose → dated H5 + Analyze (rat) + kpMS manifest CSV (refuses archival `ehram_results.h5`) |
| `run_full_stack.ps1` | PowerShell (OEM + DLC) | End-to-end workstation orchestrator (YOLO → mouse pose → rat land+Analyze → mouse land → rat/mouse kpMS) |

Rats with `.slp`: SLEAP-130. Mice / no-SLP: YOLO path above (FRCNN A/B still optional per spike 04).

## Train / label (this machine; not required to re-run on other machine if weights present)

| Script | Role |
|--------|------|
| `select_label_frames.py`, `install_diverse_label_pack.py` | Frame packs |
| `init_dlc_sa_project.py`, `seed_dlc_collected_data.py`, `launch_label_gui.py` | DLC project + napari |
| `train_memory_replay_d.py`, `train_memory_replay_sleap_boxes.py`, `build_sleap_bbox_train_map.py` | Ladder D train |
| `select_hard_frames.py`, `build_sleap_coco_pseudo.py` | Earlier ladder C helpers |
| `smoke_zero_shot.py`, `smoke_fine_tune_c.py` | Historical fail evidence |

## Smoke (PowerShell, repo root)

```powershell
# 1) Boxes from SLEAP (OEM) — set --video / --slp to local data
uv run python ehram_sa_tvm_repose/scripts/export_sleap_bboxes.py `
  --mode fixed --fixed-side 130 `
  --video <path\to\video.mp4> `
  --slp <path\to\video.h5.slp> `
  --out ehram_sa_tvm_repose/out/sleap_bbox/bboxes.npz

# 2) Pose-only ladder D (DeepLabCut sister checkout)
cd ..\DeepLabCut
.\.venv\Scripts\python.exe `
  ..\OpenEthoMaze\ehram_sa_tvm_repose\scripts\smoke_sleap_bbox_pose.py `
  --mode finetune `
  --dotsize 2 `
  --video <path\to\video.mp4> `
  --bboxes ..\OpenEthoMaze\ehram_sa_tvm_repose\out\sleap_bbox\bboxes.npz `
  --dest ..\OpenEthoMaze\ehram_sa_tvm_repose\out\sleap_bbox\smoke `
  --fine-tune-pose ..\OpenEthoMaze\inputs\models\sa_tvm_ladder_d\snapshot-best-050.pt
```

**Batch** (see runbook §5b):

```powershell
uv run python ehram_sa_tvm_repose/scripts/batch_sleap_bbox_pose.py `
  --data-dir <DATA> --out ehram_sa_tvm_repose/out/batch_pose --step boxes
# then DLC python ... --step pose --batch-size 8 --no-labeled
```

H5 land into `tracking/pose` + Analyze + kpMS: OEM pipeline (contracts 05–06; tickets 08–09) — deferred for pose-only campaign.
