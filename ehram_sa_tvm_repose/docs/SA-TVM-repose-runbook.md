# EHRAM SA-TVM re-pose runbook

Status: **handoff-ready** for pose-only ladder D on the other machine (boxes via
SLEAP-130 until detector spike ships). H5 land / Analyze / kpMS = OEM tickets 08–09.

Acronyms: **EHRAM** = escape-hole radial-arm maze; **SA-TVM** =
SuperAnimal–TopViewMouse (27-node); **OEM** = OpenEthoMaze; **DLC** = DeepLabCut;
**SLEAP** = Social LEAP Estimates Animal Poses; **QC** = quality control;
**kpMS** = keypoint-MoSeq; **FRCNN** = Faster R-CNN; **YOLO** = You Only Look Once.

Maps: pose smoke [`.scratch/ehram-sa-tvm-repose/map.md`](../../.scratch/ehram-sa-tvm-repose/map.md);
batch pipe [`.scratch/ehram-sa-batch-pipe/map.md`](../../.scratch/ehram-sa-batch-pipe/map.md).

## 1. Destination

**Other machine:** whole stack on **Windows** — detect/box → fixed n×n → ladder-D
SA-TVM pose → land `tracking/pose` in dated `ehram_results_sa_tvm_<YYYYMMDD>.h5`
→ Analyze → kpMS pose-only (**CPU**, parallel). Never overwrite archival
`ehram_results.h5`.

**This laptop:** ladder D proven; `out/` is ephemeral/gitignored.

## 2. Locked contracts

| Topic | Lock |
|-------|------|
| Live skeleton | Native SA-TVM **27** |
| Spot | `head_midpoint`; fallback `nose` → `neck` → `mouse_center` → invalidate |
| Crop | Profile **fixed n×n** on box center: rat **130**; mouse **N** (spike; prior ~290 @ 1440×1080) |
| Boxes | Spike winner (FRCNN/YOLO); **SLEAP-130** optional rat fallback when `.slp` / detector weak |
| H5 | Primary `tracking/pose`, `pose_source=superanimal_topviewmouse`; blob storage only; ambulation primary = pose-derived `spot` |
| Weights | Folder `inputs/models/sa_tvm_ladder_d/` (yaml/README in git; **`.pt` from lab network share** — not git; HF optional later). Not `ehram_sa_tvm_repose/out/` |
| Mask | Optional after detector QC |

## 3. Other machine — install

1. `git pull` OEM → for pose day: `uv sync --extra gui --extra sleap --extra kpms` (avoid `--extra lab` / `local-service` unless you need GGUF — that pulls `llama-cpp-python` and needs MSVC).
2. Sister DeepLabCut: `uv sync` with the **CUDA Torch** `tool.uv.sources` pin (PyPI default is CPU). Confirm `torch.cuda.is_available()`.
3. Copy `maze/pipeline/paths_local.example.py` → `paths_local.py`; set **this machine’s** `DATA_DIR` / output H5 name.
4. Confirm weights: copy `snapshot-best-050.pt` from the lab/school `inputs/models/` share into `inputs/models/sa_tvm_ladder_d/` (see `inputs/models/README.md`).
5. Hardware note: ~128 GB RAM, 24 GB VRAM, ≤32 workers — GPU for Torch; **CPU kpMS** with high parallelism. WSL GPU kpMS is out of scope.

Script index: [`scripts/README.md`](../scripts/README.md). Ladder D train lore: [`LADDER_D.md`](LADDER_D.md).

## 4. Other machine — ordered pipeline

1. Stage raw videos under the local data root.
2. **Boxes:** SLEAP → `export_sleap_bboxes.py --mode fixed --fixed-side 130` (rats with `.slp`). Later: detector → same `bboxes.npz` (`xywh` + `valid`).
3. Optional: `mask_ehram_video.py` if still useful for QC.
4. **Pose (GPU):** `smoke_sleap_bbox_pose.py --mode finetune` with default ladder-D checkpoint.
5. Land predictions into OEM **`tracking/pose`** (ticket 08 / persist helpers) → new dated H5.
6. OEM **Analyze** (pose-primary).
7. **kpMS pose-only** on that H5 (CPU).

## 5. Smoke command sequence (PowerShell)

From OEM repo root. Replace video/SLP paths with local data (do not hardcode lab drives into `maze/`).

```powershell
# --- OEM env: fixed-130 boxes from SLEAP ---
uv run python ehram_sa_tvm_repose/scripts/export_sleap_bboxes.py `
  --mode fixed --fixed-side 130 `
  --video <DATA>\Test1.mp4 `
  --slp <DATA>\Test1.h5.slp `
  --out ehram_sa_tvm_repose/out/sleap_bbox/bboxes.npz

# --- DLC sister env: ladder-D pose-only ---
cd ..\DeepLabCut
.\.venv\Scripts\python.exe `
  ..\OpenEthoMaze\ehram_sa_tvm_repose\scripts\smoke_sleap_bbox_pose.py `
  --mode finetune `
  --dotsize 2 `
  --video <DATA>\Test1.mp4 `
  --bboxes ..\OpenEthoMaze\ehram_sa_tvm_repose\out\sleap_bbox\bboxes.npz `
  --dest ..\OpenEthoMaze\ehram_sa_tvm_repose\out\sleap_bbox\smoke_test1 `
  --fine-tune-pose ..\OpenEthoMaze\inputs\models\sa_tvm_ladder_d\snapshot-best-050.pt
```

Default `--fine-tune-pose` already points at `inputs/models/sa_tvm_ladder_d/` when the script lives in this repo.

**Pass bar (rats):** spot-chain @0.5 roughly matching ladder D (~≥0.95 on known Test1-class clips). Overlays under `--dest`.

## 5b. Batch pose (whole dataset, SLEAP-130)

Script: [`scripts/batch_sleap_bbox_pose.py`](../scripts/batch_sleap_bbox_pose.py). Discovers `*.slp` under `--data-dir`, strips `.h5` / `.predictions` to match sibling `.mp4`, prefers `*.h5.slp` over `*.predictions.slp`, mirrors relative folder under `--out` (so Cohort 1/2 `Test N` do not collide). Skips dests that already have `bboxes.npz` / `finetune/*.h5` unless `--force`.

**Quiet bar:** terminal shows a rich Progress bar; detail → `<out>/batch.log`. Optional `--workers N` for boxes (CPU); pose stays serial. `--fail-fast` stops on first error. Needs `rich` (`uv sync --extra dev`, or `uv add rich` / DLC: add `rich` then sync).

```powershell
# --- 1) Boxes (OEM) ---
cd E:\OpenEthoMaze
uv run python ehram_sa_tvm_repose/scripts/batch_sleap_bbox_pose.py `
  --data-dir <DATA> `
  --out ehram_sa_tvm_repose/out/batch_pose `
  --step boxes `
  --fixed-side 130 `
  --workers 4

# Optional smoke of discovery only:
#   ... --dry-run --limit 3

# --- 2) Pose (DLC GPU env; serial) ---
cd E:\DeepLabCut
.\.venv\Scripts\python.exe `
  E:\OpenEthoMaze\ehram_sa_tvm_repose\scripts\batch_sleap_bbox_pose.py `
  --data-dir <DATA> `
  --out E:\OpenEthoMaze\ehram_sa_tvm_repose\out\batch_pose `
  --step pose `
  --batch-size 8 `
  --no-labeled `
  --fine-tune-pose E:\OpenEthoMaze\inputs\models\sa_tvm_ladder_d\snapshot-best-050.pt
```

Per-stem layout: `bboxes.npz`, `bboxes.json`, `finetune/*.h5` (+ labeled mp4 if you omit `--no-labeled`). Summary JSON: `batch_summary_boxes.json` / `batch_summary_pose.json` under `--out`. Verbose: `batch.log`.

**Retry subset:** `--stems-file path.txt` (one stem per line). Example Cohort 2 Training gaps: `ehram_sa_tvm_repose/out/batch_pose_retry_cohort2_training.txt` (85 stems).

Videos **without** `.slp` are skipped (detector path later). Batch land into dated `tracking/pose` H5 is still ticket 08 / separate — this campaign stops at pose H5s + QC.

## 6. This machine — evidence (historical)

| Stage | Result |
|-------|--------|
| Zero-shot / fine-tune C | **FAIL** spot |
| **Ladder D** (MR + fixed 130) | **PASS** — Test1 ~99.9%, Test184 ~99.1% |

Train artifacts remain under gitignored `out/ladder_d/`; handoff weight is the copy in `inputs/models/`.

## 7. Mouse plug-in (KesnerLab / no SLEAP)

Same factory + spot contract. Crop side = mouse profile **N** (linear prior **~290** @ 1440×1080; measure after first boxes). Do not assume rat ladder-D alone is enough for mouse spot-chain.

**Dataset note:** `EHRAM_KesnerLab_Vids_for_DOH` — 3 mouse cohorts (**524** mp4 @ 1440×1080 / 20 fps; **ignore `bork/`**), metadata in `EHRAM_manifest.csv` (31 mice: `Coh1` A–I [169 mp4], `Coh2` A–I [199 mp4, includes 1 unlabeled extra clip in `Recovery/`], `Coh4` A–M [156 mp4]; nested `Animal <X>/` subdirs in `Coh1` Training 2/3 & all `Coh2`; disk typos `Habtuation` & `Traininig 2`). Do not hardcode that path into `maze/`.

### 7a. YOLO boxes (first path)

Needs `uv sync --extra yolo` (Ultralytics only; avoids `local-service` / llama.cpp MSVC). Scripts under `ehram_sa_tvm_repose/scripts/`.

```powershell
# 1) Stratified label pack (~3 clips × 4 sessions × 10 frames)
uv run python ehram_sa_tvm_repose/scripts/select_detector_label_frames.py `
  --data-dir <KesnerLab root> `
  --out ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_pack `
  --clips-per-session 3 --frames-per-clip 10 --species mouse

# 2) Draw one tight animal box per frame (OpenCV)
uv run python ehram_sa_tvm_repose/scripts/label_yolo_boxes.py `
  --pack ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_pack

# 3) Train/val YOLO dataset + fine-tune
uv run --extra yolo python ehram_sa_tvm_repose/scripts/build_yolo_dataset.py `
  --pack ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_pack
uv run --extra yolo python ehram_sa_tvm_repose/scripts/train_yolo_detector.py `
  --data ehram_sa_tvm_repose/out/detector_labels/kesner_mouse_yolo/dataset.yaml

# 4) Full cohort → bboxes.npz (after best.pt exists)
# Default --box-mode natural = tight YOLO xywh (preferred for mice).
# --box-mode fixed --fixed-side 290 = rat-style square crop on center.
uv run --extra yolo python ehram_sa_tvm_repose/scripts/batch_yolo_bboxes.py `
  --data-dir <KesnerLab root> `
  --out ehram_sa_tvm_repose/out/batch_pose_kesner_mouse `
  --weights <run>/weights/best.pt --box-mode natural
```

Then pose with existing `smoke_sleap_bbox_pose.py` / batch pose consumer pointing at those `bboxes.npz`. FRCNN FT A/B remains optional (spike 04) if YOLO fails mouse spot gates.

## 8. Out of scope

- Retrain ladder D on the other machine (unless weights missing).
- WSL GPU kpMS race.
- SA-Quadruped; manuscript deliverables tree.
- Detector winner packaging → add `inputs/models/detector_<winner>/` after spike 04.
