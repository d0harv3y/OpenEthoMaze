# Kesner-lab EHRAM mouse YOLO detector (`yolov8n`)

| Field | Value |
|-------|--------|
| Files | `best.pt` (~5.95 MB, **lab share / local only — not in git**), `train_meta.json` (tracked) |
| Architecture | Ultralytics **YOLO** (`yolov8n`, single class `mouse`, `imgsz=640`, 80 epochs, seed 42) |
| Train story | Stratified human-labeled frames from Kesner-lab 1440×1080 @ 20 fps EHRAM mouse videos (`Coh4`; 2026-12-15) |
| Generalization QC | Zero-shot verified on unseen `Coh1` (18–20/20 frames) and `Coh2` (15–19/20 frames) without retraining |
| Infer | Natural-box export via `ehram_sa_tvm_repose/scripts/batch_yolo_bboxes.py` → stock zero-shot **SA-TVM** pose (`batch_bbox_pose.py --mode stock`) |
| Default wiring | `ehram_sa_tvm_repose/scripts/run_full_stack.ps1` (`$YoloWeights` defaults to `inputs\models\kesner_mouse_yolov8n\best.pt`) |

Place `best.pt` next to this README (same folder) from the school / lab network
copy of `inputs/models/`. Do **not** commit `*.pt` weights to git.
