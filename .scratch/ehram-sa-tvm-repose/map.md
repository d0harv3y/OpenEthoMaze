# Wayfinder map — EHRAM SA-TVM re-pose

Label: `wayfinder:map`

## Destination

A **rat-first SuperAnimal–TopViewMouse (SA-TVM) re-pose runbook** (plus smoke evidence) for this machine: dual pose outputs (sidecars + OEM `tracking/anatomical`), EHRAM-specific masking, native **27-node** contract with legacy 8-node alias map, adaptation ladder that prefers **SLEAP pseudo-label fine-tune** over trusting zero-shot/`video_adapt` on rats, and a **mouse plug-in** that expects **zero-shot**. Runbook lives under tracked pilot root [`ehram_sa_tvm_repose/`](../../ehram_sa_tvm_repose/) (sister to `of_rear_classifier/`), **not** untracked `docs/deliverables/`. Full-cohort batch and metrics H5 rewrite belong on the other machine — outside this map’s finish line.

## Notes

- Domain: EHRAM / RAM pose re-estimation; skills: grilling, domain-modeling, research; OEM `docs/roadmap.md` (SA-TVM for OF frailty; maze 8-node replacement on roadmap), `maze/core/anatomy.py`, `docs/handoffs/2026-10-29-superanimal-of-frailty.md`
- Videos: `Desktop/ehram/IMPRESS_ehram_standard format` (paired SLEAP `.h5.slp` / `.predictions.slp`)
- **SA-TVM** (27) for overhead EHRAM; **SA-Quadruped** out (different skeleton, side-view training)
- Live pose alphabet: **native SA-TVM 27**; old SLEAP 8-node is **legacy alias / pseudo-label source**, not the live contract
- Dual landing: DLC/SA sidecars beside videos **and** `tracking/anatomical` (`pose_source=superanimal_topviewmouse`)
- Rats: zero-shot as baseline only → prefer fine-tune from remapped SLEAP (C); `video_adapt` secondary; manual SA labels (D) if C fails
- Mouse plug-in: same factory + mask + spot contract; **expect zero-shot**
- Masking: EHRAM radial geometry ≠ OF frailty diamond; SA `cropping=` is AABB-only — need pre-process mask; lean toward projected RAM template
- Timing risk: nominal **30 fps** camera, but AnyMaze/PC lag dropped many frames — naive 1/30 Δt overestimates speed (see temporal-rate ticket)
- Refer to tickets **by title**, not bare numbers

## Decisions so far

<!-- one line per closed ticket: [title](issues/NN-slug.md): gist -->

- [EHRAM mask vs OF floor-quad](issues/09-ehram-mask-vs-of-floor-quad.md): OF taught derived masked video + AABB-only SA crop + KP in original frame; EHRAM cannot reuse the diamond — use projected RAM template / H5 calib / legacy `global_template` instead ([research](research/09-ehram-mask-vs-of-floor-quad.md)).
- [Zero-shot vs video_adapt vs transfer for top-down rat maze](issues/03-zero-shot-vs-adapt-vs-transfer-rat-maze.md): rats = zero-shot QC baseline → prefer SLEAP fine-tune (C); try `video_adapt` after C fails only if masked zero-shot still has strict high-likelihood anatomy and residual is appearance/jitter — else manual D; mice plug-in expects zero-shot ([research](research/03-zero-shot-vs-adapt-vs-transfer-rat-maze.md)).
- [SLEAP-to-SA fine-tune path](issues/02-sleap-to-sa-fine-tune-path.md): no native SLEAP→SA API; smoke = remapped SLEAP → video-adapt COCO → `adaptation_train` (~50–100 frames), keep SA-TVM 27 head ([research](research/02-sleap-to-sa-fine-tune-path.md)).
- [Legacy 8-node to SA-TVM alias map](issues/01-legacy-8-node-to-sa-tvm-alias-map.md): map by name; paws → shoulders/hips (no SA-TVM paws); spine → `mouse_center` (alt `mid_back`); tail → `tail_base` ([research](research/01-legacy-8-node-to-sa-tvm-alias-map.md)).
- [Spot definition under SA-TVM](issues/04-spot-definition-under-sa-tvm.md): spot = `head_midpoint` (single node; anterior + jitter intent); fallback `nose` → `neck` → `mouse_center` → invalidate; no separate `fore` for SA EHRAM appendix.
- [Pose QC pass/fail gates](issues/06-pose-qc-pass-fail-gates.md): spot-chain + short anatomy likelihood floors; visual = new SA overlays only (SLEAP side-by-side only if manual HITL labels); fail → prefer fine-tune C. Exact numeric floors deferred to smoke.
- [Pick smoke video set](issues/05-pick-smoke-video-set.md): library = 2× Cohort1–3 + 2 hab (triads verified); ticket 07 minimum = **Test 1** only until breadth needed.
- [AnyMaze frame drops and temporal rate](issues/11-anymaze-frame-drops-temporal-rate.md): RAM ambulation collapses bit-identical poses → accumulated Δt (`speed_dt_mode=duplicate_collapse`); pose keeps all frames; AnyMaze stamps still preferred for true drops between different frames.
- [EHRAM mask contract](issues/10-ehram-mask-contract.md): black outside projected hub+8 arms; per-trial calib; derived masked mp4 + SA `cropping=None`; smoke default **leave holes lit** (misaligned `escape_holes`; `--cut-holes` opt-in).
- [Runbook structure and handoff](issues/08-runbook-structure-and-handoff.md): stub [`ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md`](../../ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md); §3 evidence TBD until smoke; DLC-from-source factory like OF frailty.

## Not yet specified

- Mouse QC thresholds once collaborator video arrives (still expect zero-shot)
- Whether remapped SLEAP limbs are too dirty → escalate to manual SA labels (D)
- Other-machine batch orchestration, scale storage layout, full metrics H5 rewrite recipe
- How appendix / latency / region-code paths treat **invalid spot frames** (drop vs carry-forward vs bout rules) — parked from spot ticket
- Exact QC likelihood floors / frame-gap cutoffs (need smoke numbers)
- Whether AnyMaze timestamps are actually recoverable (action on user; else duration÷n_frames stands)

## Out of scope

- Full-cohort SuperAnimal inference on this machine
- Full replacement of pose-derived columns in `ehram_results.h5` as this map’s destination
- SA-Quadruped as EHRAM pose factory
- Reusing OF frailty floor-quad polygons as-is for EHRAM
- Cross-campus video share / IT VPN (separate ops thread)

## Frontier (hint)

**Ladder D smoke resolved** (manual SA labels + memory-replay + fixed 130 SLEAP boxes): Test1 spot ~99.9%, unseen Test184 ~99.1%. Remaining map work is packaging, not pose invent: fill runbook §3 evidence links; dual-land `tracking/anatomical` + other-machine cohort (out of this machine’s finish line); mouse QC when video arrives; AnyMaze timestamp recovery (user); exact QC numeric floors from these smoke numbers.
