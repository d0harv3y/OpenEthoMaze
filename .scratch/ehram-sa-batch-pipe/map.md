# Wayfinder map — EHRAM SA batch pipe (pose → H5 → kpMS)

Label: `wayfinder:map`

## Destination

A **cleaned OEM analysis path** plus **`ehram_sa_tvm_repose` handoff scripts** so the **other machine** can run the **whole stack** (detect/box → ladder-D SA-TVM pose → land `tracking/pose` → OEM analyze → anatomical-only kpMS) and write a **new dated** results file `ehram_results_sa_tvm_<YYYYMMDD>.h5` for the arriving **rat + mouse** batch — without overwriting archival `ehram_results.h5`.

## Notes

- Domain: EHRAM/RAM + mouse OF-style arenas; SA-TVM ladder D already proven on rats (fixed-130 SLEAP boxes, shuffle 3). Skills: grilling, domain-modeling, research.
- Prior pose map (smoke only): [`.scratch/ehram-sa-tvm-repose/map.md`](../ehram-sa-tvm-repose/map.md) — do not reopen ladder D unless detector spike regresses pose.
- **Execution allowed in this map** (override of pure-plan default): land demotions + scripts in-repo; other machine runs them.
- Vocabulary: kpMS **fused** ≠ ambulation **`spot_hybrid`**. Primary H5 pose group = **`tracking/pose`** (was `tracking/anatomical`). Blob stays **`tracking/blob`** as fallback storage only — not a peer kpMS/ethogram stream.
- Detector spike (**FRCNN FT vs YOLO**) decides the no-SLEAP front-end; **mask optional** once detector QC passes.
- Factory: DeepLabCut from source + OEM `uv` lab extras; kpMS GPU via existing WSL path if that machine has it.

### Current campaign (other machine — today)

**Pose estimation only** — not full stack in one shot.

**Deferred:** OEM Analyze batch, kpMS fit/apply, ticket **10** (revisit after full-dataset pose). Radial-arm Analyze `duplicate_collapse` already shipped — leave alone.

#### Pose-day checklist

**Before leave / on other machine**

- [ ] `git pull` OEM; `uv sync --extra gui --extra sleap --extra kpms` (not full `lab` unless MSVC + GGUF needed)
- [ ] Sister **stock** DeepLabCut + Torch GPU `.venv`
- [ ] `paths_local.py` from example — local `DATA_DIR` / dated `OUTPUT_H5` name (`ehram_results_sa_tvm_<YYYYMMDD>.h5`); never archival `ehram_results.h5`
- [ ] Copy `snapshot-best-050.pt` from lab/school `inputs/models/` share into `inputs/models/sa_tvm_ladder_d/` (+ yaml/README already in git)
- [ ] Stage rat videos (+ `.slp` where SLEAP-130 is the box source)
- [ ] Inventory: which stems have `.slp` vs need detector later

**Batch (rats with `.slp`, fixed-130)** — runbook §5b / `batch_sleap_bbox_pose.py`

- [ ] Optional: `mask_ehram_video.py` per clip (or point batch at masked mp4s)
- [ ] OEM: `batch_sleap_bbox_pose.py --step boxes --data-dir <DATA>`
- [ ] DLC: same script `--step pose --batch-size 8 --no-labeled`
- [ ] QC: spot-chain on a few stems; skim `batch_summary_*.json`
- [ ] Land into dated `tracking/pose` H5 later (smoke_land is Test1-only; **skip Analyze** today)

**Stop when**

- [ ] Rats-first pose corpus in dated H5 + QC notes
- [ ] Do **not** run Analyze batch / kpMS / ticket 10 today

Commands: [`ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md`](../../ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md) §5; script index [`scripts/README.md`](../../ehram_sa_tvm_repose/scripts/README.md).

## Decisions so far

- [DLC Faster R-CNN detector fine-tune path](issues/01-dlc-frcnn-detector-finetune-path.md): COCO + `adaptation_train(epochs=0, detector_epochs=N)` from stock FRCNN; infer with customized detector + ladder-D pose. **Loader is not box-only** — need real SA-TVM keypoints beside boxes ([research](research/01-dlc-frcnn-detector-finetune-path.md)).
- [OEM YOLO box train/infer path](issues/02-oem-yolo-box-train-infer-path.md): Service has single-frame Ultralytics infer only; spike needs offline train + full-video → `bboxes.npz` scripts in `ehram_sa_tvm_repose/` ([research](research/02-oem-yolo-box-train-infer-path.md)).
- [Analysis pipe demotion surface area](issues/03-analysis-pipe-demotion-surface-area.md): Touch list for pose-primary demotion; critical gap = Analyze still not H5-pose-first; keep blob writers, drop fused product ([research](research/03-analysis-pipe-demotion-surface-area.md)).
- [Detector spike protocol](issues/04-detector-spike-protocol.md): Shared ~80–120-frame labels; rats Test1/184 + 2 mouse clips (`Training 1` + `Recovery`/`SD`, skip `old`/`bork`); profile fixed n×n crops (rat 130, mouse N≈290 prior); recall@0.5≥0.90, rat spot≥0.95, mouse spot≥0.85; SLEAP-130 stays optional rat fallback.
- [tracking/pose H5 contract](issues/05-tracking-pose-h5-contract.md): New writes → `tracking/pose`; readers `pose`→`anatomical`→sidecar; `pose_source` += `superanimal_topviewmouse`; blob storage/fallback only (no fused); primary ambulation = pose-derived `spot`, keep writing `spot_hybrid` transitionally.
- [Other-machine whole-stack SOP](issues/06-other-machine-whole-stack-sop.md): OEM git + stock DLC sister; Windows full stack (Torch GPU, kpMS CPU parallel); weights in `inputs/models/` + README (not gitignored `out/`); pipeline raw→detect→fixed-n→ladder-D→`tracking/pose` dated H5→Analyze→kpMS pose-only. WSL GPU out of scope.
- [Package SA repose handoff](issues/07-package-sa-repose-scripts-for-handoff.md): `inputs/models/sa_tvm_ladder_d/` + READMEs; runbook § other-machine + smoke; `smoke_sleap_bbox_pose` defaults to ladder-D path; detector bundle TBD after spike.
- [OEM analyze + dated H5](issues/08-oem-analyze-and-new-h5.md): `paths_local.OUTPUT_H5` → `ehram_results_sa_tvm_<YYYYMMDD>.h5`; never archival; land `tracking/pose` then Analyze pose-first; **rats-only** first campaign; impl seam = research 03 A–B (kpMS = 09).
- [kpMS pose-only on new H5](issues/09-kpms-pose-only-on-new-h5.md): single `pose/` product; one seed/param combo; upstream-ish hyps (nlags=3, conf=0.5, PCA latent, κ-scan); 27 SA-TVM nodes, heading nose→tail_base; fit from pose-filled dated H5 (Analyze not hard gate).
- [kpMS duplicate-frame collapse](issues/10-kpms-duplicate-frame-collapse.md): decision = collapse at preprocess; **impl deferred** until full-dataset pose exists for outcome comparison.
- [KesnerLab mouse YOLO boxes](issues/11-kesner-mouse-yolo-boxes.md): 156 mp4 (skip `bork/`); YOLO script chain landed; label→train→batch next; mouse **N** still measured during spike.

## Not yet specified

- Measured mouse fixed-side **N** after first YOLO boxes (prior ≈290 @ 1440×1080)
- Mouse `animal_id` / discovery roots for a **later** dated H5 (deferred from 08)
- When to schedule Analyze + kpMS after pose batch lands
- Ticket 10 impl timing (after pose corpus + timing A/B)

## Out of scope

- Full historical re-pose of archival EHRAM cohort on this laptop
- Reintroducing blob/fused as peer kpMS products
- SA-Quadruped
- Manuscript deliverables tree / untracked `docs/deliverables/`
