# kpMS duplicate-frame collapse (EHRAM timebase)

Type: task  
Status: deferred  
Blocked by: 09  

Defer until: full-dataset `tracking/pose` exists and Analyze/kpMS outcomes can be compared with vs without collapse.

Parent: [EHRAM SA batch pipe map](../map.md)

Related: [AnyMaze frame drops / temporal rate](../../ehram-sa-tvm-repose/issues/11-anymaze-frame-drops-temporal-rate.md) (Analyze already collapses for ambulation Δt); `maze.pipeline.metrics.frame_timing`.

## Question

How should **kpMS** (keypoint-MoSeq) treat bit-identical consecutive poses on EHRAM video (held/duplicate frames from AnyMaze lag)? Leave them so the model segments a freeze syllable, or **collapse** at preprocess?

## Decision (HITL 2026-03-11)

**Collapse at kpMS preprocess** — do not leave acquisition holds as ethology.

- Same equality rule as Analyze ambulation (`unique_pose_frame_indices` / bit-identical XY).
- Keep **`source_frame_indices`** so apply / overlays / syllable→video sync stay correct.
- keypoint-MoSeq assumes **equal timesteps** on the series it sees → collapsed series uses a **constant** step; retarget **κ / median syllable duration in seconds** (unique-content rate, not fake nominal 30 fps). Test1-class: ~39% duplicate steps → unique rate ≈ 18 fps over container duration.
- Scope default: **radial-arm / EHRAM** pose product (parallel to trial `speed_dt_mode=duplicate_collapse`). Circular/VAST unchanged unless separately justified.
- Provenance: record `kpms_dt_mode=duplicate_collapse`, `n_source_frames`, `n_collapsed`, project/effective fps used for κ.

**Not this ticket:** inventing variable-Δt inside keypoint_moseq; thinning the stored `tracking/pose` H5; treating true drops between *different* frames (still need AnyMaze stamps).

## Implementation sketch

1. Reuse or thin-wrap `maze.pipeline.metrics.frame_timing` from `maze.kpms.preprocess` / `build_kpms_inputs` after pose load, before `finalize_kpms_recording_*`.
2. Subset coordinates, confidences, and `source_frame_indices` together.
3. FitConfig / project config: document effective fps for κ-scan (~400 ms median → frames at collapsed rate).
4. Tests: synthetic plateau → shorter recording length; indices map back; no-op when no duplicates.
5. Optional GUI/CLI flag later; EHRAM default on.

## Acceptance

- [ ] EHRAM kpMS fit/apply inputs drop bit-identical consecutive frames
- [ ] `source_frame_indices` preserved for video alignment
- [ ] Provenance + κ docs mention collapsed timebase
- [ ] Focused unit tests; smoke on Test1 pose H5 shows `n_collapsed < n_source`

## Comments

- 2026-03-11: Chose collapse over “let it segment freeze”; bandage alternative (post-hoc merge hold syllable) rejected as default contract.
- 2026-03-11 (HITL): **Defer impl** until pose for the full dataset is in hand and impact on analysis can be evaluated. Near-term other-machine day = **pose estimation only**, not full stack (Analyze + kpMS) in one shot.
