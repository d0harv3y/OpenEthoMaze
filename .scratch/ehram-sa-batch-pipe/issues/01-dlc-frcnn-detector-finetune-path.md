# DLC Faster R-CNN detector fine-tune path

Type: research  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

What is the concrete DeepLabCut (from-source) path to **fine-tune the SuperAnimal Faster R-CNN** on a small set of animal boxes (COCO/xywh), then run top-down pose with our ladder-D pose snapshot — including CLI/API knobs (`detector_epochs`, checkpoints, how boxes are labeled), and what fails on rats/mice without a mask?

## Answer

Use a small COCO project with checked `[x,y,w,h]` boxes **and** valid SA-TVM 27-keypoint records (this checkout’s `COCOLoader` rejects truly box-only annos). Call `adaptation_train(epochs=0, detector_epochs=N)` from stock `superanimal_topviewmouse_fasterrcnn_resnet50_fpn_v2.pt`; checkpoints land in `<project>/checkpoints/`. Infer with `video_adapt=False`, `customized_detector_checkpoint=` + ladder-D `customized_pose_checkpoint=`. `video_adapt` is pseudo-label self-train on `videos[0]` only — not manual-box FT. Full write-up: [research/01-dlc-frcnn-detector-finetune-path.md](../research/01-dlc-frcnn-detector-finetune-path.md).

## Comments

- 2026-12-10: Research by [Research DLC FRCNN FT](2c1bdee8-e3c3-47a9-97e6-eda7e9b1f776).
