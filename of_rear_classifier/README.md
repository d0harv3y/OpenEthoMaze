# of_rear_classifier

Sturman / SuperAnimal open-field **rearing MLP** pilot (Supported / Unsupported /
Grooming / None). Seed of a future extractable OF frailty tree — **not** OEM DAQ
library code.

Design dictionary: [`docs/data_dictionaries/INFO_of_rear_classifier.md`](../docs/data_dictionaries/INFO_of_rear_classifier.md).

## Isolation contract

| May import | Must not import |
|------------|-----------------|
| `maze.pipeline.open_field.dlc_h5` | `maze.controller.*` |
| `maze.pipeline.open_field.floor_quad` (fit helpers only if needed) | acquisition GUI, local-service, kpMS |
| stdlib / numpy / pandas / (optional) torch | geometric `rear_proxy_*` as training labels |

Skeleton features, windowing, MLP, labels, bout post-process, and train/eval live
**here**. Do not grow rearing MLP into `maze/pipeline/open_field`.

Geometric Parks #7 proxy remains interim in maze; this root owns the classifier path.

Archival MoSeq pilots: [`moseq-mountain/`](../moseq-mountain/).

## Layout

```text
of_rear_classifier/          # this root (repo child)
  of_rear_classifier/        # importable package
  tests/
  scripts/                   # CLIs later
  README.md
```

## Run (OEM uv env)

From OpenEthoMaze repo root (`pythonpath` includes `of_rear_classifier/`):

```powershell
uv run pytest of_rear_classifier/tests -q
# package root must be on path (pytest.ini already sets pythonpath):
uv run python -c "import sys; sys.path.insert(0, 'of_rear_classifier'); from of_rear_classifier.skeleton import FEATURE_NAMES; print(len(FEATURE_NAMES))"
```

H5 smoke:

```powershell
uv run python of_rear_classifier/scripts/smoke_h5.py `
  --h5 "D:\Open Field - superanimal\Test 27_superanimal_topviewmouse_….h5" `
  --quad-csv "D:\DeepLabCut\of_frailty\floor_quads\floor_quads.csv" `
  --max-frames 300
```

## Pilot — kpMS bout × Sturman mean/range → HDBSCAN

Alternative to the framewise MLP: summarize each kpMS syllable bout with Sturman
S/A/Ar **mean** and **range**, then cluster.

```powershell
uv sync --extra kpms
uv run python of_rear_classifier/scripts/cluster_kpms_bouts_sturman.py `
  --kpms-root "D:/Open Field Frailty/Open Field - kpms_sa13_per_video" `
  --h5-dir "D:/Open Field Frailty/Open Field - superanimal" `
  --quad-csv "D:/DeepLabCut/of_frailty/floor_quads/floor_quads.csv" `
  --video-ids "Test 103,Test 133,…" `
  --scorer DOH `
  --out-dir of_rear_classifier/runs/kpms_bout_sturman_hdbscan
```

Writes `bout_sturman_mean_range.csv`, `bout_clusters.csv`, `cluster_rear_enrichment.csv`.

## Goal A — Sturman LOOCV

```powershell
uv run --extra sleap python of_rear_classifier/scripts/run_sturman_loocv.py `
  --oft-root "C:\Users\admin\code\DLCAnalyzer\data\OFT" `
  --out-dir of_rear_classifier/runs/sturman_loocv
```

Writes `fold_metrics.csv` + `summary.json` (20 videos × Jin/Furkan/Oliver).
Needs torch (`--extra sleap` or lab). See INFO for numbers.

## Rat maze / EHRAM / ELE pose (Sturman-faithful SA)

8-node `combo_mazes_1` preds are not enough for Sturman features. Path:
SuperAnimal TopViewMouse + **video adapt** on the GPU box (no new hand labels).
Run card + YAML I/O: [`docs/RAT_SA_VIDEO_ADAPT.md`](docs/RAT_SA_VIDEO_ADAPT.md).
Script (DeepLabCut env): `DeepLabCut/scratch/rat_sa_video_adapt_infer.py`.

## Status / goals

Ladder (full text in INFO): **A** Sturman LOOCV ✓ → **B** Davis transfer (2–5
labeled vids) → **C** FI `rear_ml_*` → **D** optional multi-rater dense.

Goal A complete. Goal B: per-video CPU kpMS ✓ + **labeler app** (hypnogram,
manual `[`/`]` ranges, per-scorer CSVs for collaborators) — see
[docs/WEEKEND_KPMS.md](docs/WEEKEND_KPMS.md). Data root:
`D:\Open Field Frailty\`. Goal B set: Tests **42, 77, 111, 222**.

```powershell
# Labeler app (PySide6 — needs: uv sync --extra gui)
uv run python of_rear_classifier/scripts/label_syllable_bouts.py `
  --video "D:\Open Field Frailty\Open Field - mp4\Test 42.mp4" `
  --bouts "D:\Open Field Frailty\Open Field - kpms_sa_per_video\Test 42\model\syllable_bouts.csv" `
  --scorer YourInitials

# Writes: …\model\labels\<scorer>.csv  (+ Sturman export on key e)
```

