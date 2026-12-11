# OEM YOLO box train/infer path

Type: research  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

What exists today in OEM (`maze-local-service` / `MAZE_YOLO_WEIGHTS` / ultralytics) to **train or fine-tune a YOLO animal detector** and export per-frame boxes usable by the SLEAP-bbox-style pose-only SA path (fixed-size square on box center)? What’s missing for a minimal first-batch spike?

## Answer

OEM has Ultralytics via `local-service` + `MAZE_YOLO_WEIGHTS` and sandboxed **single-frame** `xyxy` detect — not a full-video train/export pipeline. Fixed-square `bboxes.npz` → pose-only SA is already proven. **Missing for spike:** rodent label set, YOLO train command, all-frame infer, one-animal/temporal pick, `xyxy`→fixed `xywh`, export to `bboxes.npz`, detector→pose QC. Put offline train/export under `ehram_sa_tvm_repose/scripts/` first. Details: [research/02-oem-yolo-box-train-infer-path.md](../research/02-oem-yolo-box-train-infer-path.md).

## Comments

- 2026-12-10: Research by [Research OEM YOLO boxes](da0f2b60-23e3-4bbd-a327-752db9b680b0).
