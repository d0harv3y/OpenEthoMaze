# Ladder D: manual SA labels + memory-replay fine-tune

Type: task  
Status: resolved  
Blocked by: 07  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

Ladder C (remapped SLEAP → adaptation_train) and SLEAP-bbox pose-only still fail spot QC on Test 1. Chart and scaffold **ladder D**: human-corrected **SA-TVM 27** labels on a small diverse pack, seeded for fast clicking, then DLC **memory-replay** fine-tune (`with_decoder=True`, `memory_replay=True`) with SLEAP-bbox infer.

## Plan (locked lean)

1. **Tooling:** DeepLabCut label GUI (napari / `label_frames`) — do **not** invent a new labeler. Thin OEM/DLC scripts only for project init + frame extract + seed.
2. **Seed:** mapped 8 from SLEAP; remaining channels from SA pose under SLEAP bbox (stock smoke), or blank. Human corrects.
3. **Smoke pack:** **20–30 frames** first (start ~25 on Test 1 + 1–2 other library clips if time). Expand to 50–80 only if smoke D fails.
4. **Train:** official memory-replay path; infer with SLEAP boxes (skip detector).

## Comments

- 2026-03-09: User approved chart + seed scaffold. Paper: ~10 frames enough on mouse OF with memory replay — rat EHRAM needs more; smoke D = ~25.

## Deliverables

- [x] Ticket + map frontier (this file)
- [x] `ehram_sa_tvm_repose/docs/LADDER_D.md` runbook slice
- [x] Scripts: init DLC project, select frames, seed `CollectedData`
- [x] Frame manifest for the ~25-pack (`out/ladder_d/frame_manifest.json` — **user labels next**)
- [x] Labels done (~97 frames, 7 stems; Test232 excluded)
- [x] Memory-replay train 50 epochs (shuffle 1; best@40; test mAP ~40)
- [x] SLEAP-bbox re-infer Test1 with snapshot-best-040: spot_chain_ok@0.5 = **35.7%** (was ~6.7% ladder C); head_midpoint still weak (median lik 0.04)
- [x] **Lever 1** (shuffle 2): train COCO bboxes ← SLEAP xywh (pad 0.25). Test1 SLEAP-bbox infer: spot_chain **83.6%**, HM median **0.433** (was 0.04). Tiny DLC test mAP dropped (40→20) — ignore vs pipe QC. Overlay `dotsize=2`.
- [x] Lever 2 hard-mine deferred (not needed). Test184 used as unseen holdout instead.
- [x] Fixed SLEAP box policy: `--mode fixed --fixed-side 160`, reject tiny/low-span junk; carry-forward last good. Test1 QC: spot **84.9%**, HM median **0.617** (was 0.433 / 83.6% on tight hull). Overlay `out/sleap_bbox/fixed160/`.
- [x] **fixed 130 + MR shuffle 3** + unseen **Test 184** (3216 SD): Test1 spot **99.9%** (HM med 0.90); Test184 spot **99.1%** (HM med 0.86). Overlays `out/sleap_bbox/fixed130_test1/` and `fixed130_test184/`.

## Answer

Yes for **this-machine rat smoke / ladder D**: remapped-C failed → manual D + memory-replay + SLEAP boxes (fixed 130, train/infer aligned) passes spot-chain QC on Test1 and an unseen cohort-2 clip. Recipe: `ehram_sa_tvm_repose/docs/LADDER_D.md` + shuffle 3 `snapshot-best-050.pt`.
