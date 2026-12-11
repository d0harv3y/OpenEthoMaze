# SLEAP-to-SA fine-tune path

Type: research  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

How do we turn remapped EHRAM SLEAP predictions (`.h5.slp` / `.predictions.slp` under `IMPRESS_ehram_standard format`) into a **DeepLabCut / SuperAnimal fine-tune** training set?

Cover: APIs or scripts (pseudo-label export, COCO/DLC project shape), confidence filters, frame sampling, min viable labeled-frame count for a **tiny smoke fine-tune**, and known pitfalls when source labels are a different skeleton than SA-TVM.

Depends on alias facts from [Legacy 8-node to SA-TVM alias map](01-legacy-8-node-to-sa-tvm-alias-map.md) but can start in parallel on tooling.

## Answer

No first-party SLEAP→SA importer. Prefer **path B**: remapped SLEAP → DLC video-adapt **COCO** layout (`pseudo_<stem>/images` + `annotations/train.json|test.json`) → `adaptation_train` from stock SA-TVM `hrnet_w32` + FasterRCNN snapshots → re-infer with `customized_*_checkpoint`. That reuses the PyTorch adapt train step while substituting SLEAP pseudo-labels for SA zero-shot (unlike `video_adapt=True`).

APIs: `load_slp_file` / SLEAP for read; `video_to_frames` + COCO shape from `dlc3predictions_2_annotation_from_video`; `adaptation_train`; optional heavier DLC project path via `external_data_import` + `build_weight_init` / `create_conversion_table` (`with_decoder=True` = keep 27-head fine-tune; `False` = transfer / new head).

Smoke frame count: **~50–100** diverse frames from one masked clip (wire-check ~20–50); DLC has no hard min. Gate SLEAP scores ~0.3–0.5; synthesize padded bboxes; leave unmapped SA nodes zero. Pitfalls: sparse 27 can degrade unmapped parts; limb aliases ≠ paws; transfer flags break the 27 contract; empty train.json aborts; write `pseudo_*` outside IMPRESS; 8→Sturman is not Sturman-faithful (`RAT_SA_VIDEO_ADAPT.md`). Alias table still from ticket 01.

Full write-up: [research/02-sleap-to-sa-fine-tune-path.md](../research/02-sleap-to-sa-fine-tune-path.md).

## Comments
