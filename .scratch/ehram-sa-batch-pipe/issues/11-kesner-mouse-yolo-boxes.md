# KesnerLab mouse YOLO boxes (no SLEAP)

Type: task  
Status: claimed  
Blocked by: 02, 04  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Stand up the **object-detector front-end** for the complete KesnerLab mouse cohort (`EHRAM_KesnerLab_Vids_for_DOH`, skip `bork/`) and produce per-video fixed-n `bboxes.npz` for pose-only SA-TVM.

## Answer

*(in progress)*

### Inventory (2026-12-15)

| Session | mp4 |
|---------|-----|
| Training 1 | 39 |
| Traininig 2 (disk typo) | 39 |
| Recovery | 39 |
| SD | 39 |
| **Total (ex-bork)** | **156** |

Geometry: **1440×1080 @ 20 fps**. No `.slp` companions. Crop prior **N≈290**.

### Scripts added under `ehram_sa_tvm_repose/scripts/`

1. `select_detector_label_frames.py` — stratified pack  
2. `label_yolo_boxes.py` — OpenCV one-box labeler  
3. `build_yolo_dataset.py` / `train_yolo_detector.py`  
4. `export_yolo_bboxes.py` / `batch_yolo_bboxes.py`  
5. `bbox_geom.py` — shared fixed-square helpers  

Runbook §7a + scripts README updated.

### Next

- [x] Extract label pack + human boxes (99 nonempty / 120)
- [x] `uv sync --extra yolo`; train yolov8n (80 ep; val mAP50≈0.995, recall=1.0)
- [ ] Spike QC (held-out IoU overlays); lock mouse **N**
- [~] Batch 156 → `bboxes.npz` — **stopped at 117/156** (Recovery+SD+Training 1; Traininig 2 not started). Too slow vs stock FRCNN hope.
- [x] Smoke compare: zero-shot pose with YOLO boxes vs stock FRCNN (`smoke_detector_compare.py`) — YOLO boxes win spot-chain on 3/4; prebaked-box pose ≪ stock detect+pose wall time (fair speed = YOLO export vs FRCNN detect still TBD)

Weights: `ehram_sa_tvm_repose/out/detector_train/kesner_mouse_yolov8n/weights/best.pt`

## Comments

- 2026-12-15: YOLO-first for mice (boxes only); FRCNN A/B still available if spot-chain fails.
- 2026-12-15: Added lean `--extra yolo` (ultralytics only; `local-service` still pulls llama.cpp).
- 2026-12-15: Halted full YOLO batch; comparing quality/speed on a handful of trials instead.
