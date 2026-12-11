# Ladder D — manual SA-TVM labels (EHRAM rats)

Acronyms: **SA-TVM** = SuperAnimal–TopViewMouse (27 kpts); **DLC** = DeepLabCut;
**SLEAP** = Social LEAP Estimates Animal Poses; **QC** = quality control.

## Why D

Ladder C (8-node SLEAP remap) + SLEAP-bbox infer puts keypoints *near* the animal
but likelihoods stay tiny. Video adapt / more remapped frames won’t invent ears or
`head_midpoint`. D = correct a **small** set of full (or near-full) SA labels, then
**memory-replay** fine-tune so the 27-head doesn’t forget unlabeled channels.

## Tooling

| Use | Don’t |
|-----|--------|
| DLC `create_new_project` + napari / `label_frames` | Custom label GUI |
| Seed scripts below | Trust SA seeds as GT |
| SLEAP-bbox at **infer** time | Bring back Faster R-CNN until pose is fixed |

## Frame budget

| Tier | N | When |
|------|---|------|
| Smoke D | **~25** | Test1 first pass (done) |
| Diverse D | **~12 × 6 cohorts** | Multi-cohort expand — quality varies (skip empty Test232) |
| Working | 90–120 | After diverse pack labeled |
| Stop | — | Spot-chain QC + overlays look sane |

Prefer diversity over volume: **good / mid / rough** SLEAP strata per clip, hub + arm,
≥1 hab, Cohort 1–3. Video quality changes between cohorts (better and worse).

## Seed policy

1. **SLEAP → 8 SA names** (alias map ticket 01): trust these first.  
2. **SA SLEAP-bbox H5 → other 19**: optional init; fix or delete bad ones.  
3. Always fix **`head_midpoint`** (spot contract) when visible.

## Commands (PowerShell)

### 1) Select frames + extract PNGs (OEM env)

Single-video smoke (Test1):

```powershell
cd C:\Users\d0harv3y\Code\OpenEthoMaze
uv run python ehram_sa_tvm_repose/scripts/select_label_frames.py
```

Multi-cohort expand (skips Test1; stratified good/mid/rough; masks on extract):

```powershell
uv run python ehram_sa_tvm_repose/scripts/select_label_frames.py `
  --library ehram_sa_tvm_repose/out/ladder_d/smoke_library.json `
  --n-per-video 12
uv run python ehram_sa_tvm_repose/scripts/install_diverse_label_pack.py
```

Writes `frame_manifest_diverse.json` + `frames/<stem>/`; install copies into the
existing DLC project **without** overwriting Test1 `CollectedData`.

### 2) Init DLC project (DeepLabCut env)

```powershell
cd C:\Users\d0harv3y\Code\DeepLabCut
.\.venv\Scripts\python.exe `
  C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\scripts\init_dlc_sa_project.py
```

### 3) Seed CollectedData (OEM env; needs pandas/h5py)

```powershell
uv run python ehram_sa_tvm_repose/scripts/seed_dlc_collected_data.py
```

### 4) You label

This DLC checkout needs the **gui** extra (`napari-deeplabcut` → pulls `qtpy`). Lean
`uv sync` for inference alone does **not** install it.

```powershell
cd C:\Users\d0harv3y\Code\DeepLabCut
uv sync --extra gui
# Do NOT use python -c label_frames(...) — it exits and closes napari immediately.
.\.venv\Scripts\python.exe `
  C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\scripts\launch_label_gui.py
```

`launch_label_gui.py` keeps napari alive and **auto-zooms** to keypoints each frame
with ~100% pad (`--pad 1.0`). Use `--no-autozoom` to disable.

Label **one stem at a time** via `--image-folder` (Test1 already done):

```powershell
.\.venv\Scripts\python.exe `
  C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\scripts\launch_label_gui.py `
  --image-folder C1_Test100_masked_noholes
# then: C2_Test176_SD_masked_noholes,
# C3_Test12_Train_masked_noholes, C3_Test202_SD_masked_noholes,
# Hab_Test79_masked_noholes, Hab_Test80_masked_noholes
# (skip C2_Test232 — empty maze / retired animal 3215 schedule placeholder)
```


Correct seeds; save. Then create training dataset + memory-replay train:

```powershell
cd C:\Users\d0harv3y\Code\DeepLabCut
.\.venv\Scripts\python.exe `
  C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\scripts\train_memory_replay_d.py `
  --shuffle 1 --epochs 50 --batch-size 8
# --prepare-only to build shuffle without training
```

Requires `video_sets` stems to match `labeled-data/<stem>/` folder names (install script stubs under `videos/`).
CollectedData must include an `individuals` column level (MaDLC layout) even though this is a one-rat project —
DLC memory-replay picks MaDLC whenever `individuals:` is present in `config.yaml`.

### 5) Align MR crops with SLEAP (lever 1) then re-infer

MR prep uses keypoint-hull boxes by default; infer uses SLEAP boxes. Patch train
bboxes to SLEAP before replay (shuffle 2):

```powershell
uv run python ehram_sa_tvm_repose/scripts/build_sleap_bbox_train_map.py
cd C:\Users\d0harv3y\Code\DeepLabCut
.\.venv\Scripts\python.exe `
  C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\scripts\train_memory_replay_sleap_boxes.py `
  --shuffle 2 --epochs 50
.\.venv\Scripts\python.exe `
  C:\Users\d0harv3y\Code\OpenEthoMaze\ehram_sa_tvm_repose\scripts\smoke_sleap_bbox_pose.py `
  --mode finetune --dotsize 2 `
  --fine-tune-pose ..\OpenEthoMaze\inputs\models\sa_tvm_ladder_d\snapshot-best-050.pt `
  --dest ...\out\sleap_bbox\lever1_sleap_mr
```

Handoff weight (git-tracked): `inputs/models/sa_tvm_ladder_d/snapshot-best-050.pt`.
Other-machine smoke: [`SA-TVM-repose-runbook.md`](SA-TVM-repose-runbook.md) §5.

## Done when

Overlays look anatomical on smoke library; spot-chain @0.5 no longer near-zero;
`head_midpoint` (or documented fallback) usable for appendix metrics.
