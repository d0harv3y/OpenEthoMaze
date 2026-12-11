# AnyMaze frame drops and temporal rate

Type: grilling  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

EHRAM cameras were **nominally 30 fps**, but the acquisition PC often could not keep up with **AnyMaze**’s tracking load, so the recorded video **drops many frames**. If we treat consecutive stored frames as Δt = 1/30 s, we **overestimate speed** (and distort bout / latency timing) across those jumps.

What timing contract should SA re-pose + appendix metrics use?

Decide among (or refine): trust container/`fps` metadata; estimate **effective fps** from wall-clock duration ÷ frame count; use AnyMaze/other timestamps if recoverable; **temporally downsample** pose/metrics to roughly match true acquisition rate; detect large inter-frame jumps and gate speed on those steps. Scope: smoke QC vs full metrics regen (other machine).

## Comments

- 2026-03-09 (from smoke-set HITL): User observation while re-looking at clips — drop rate is large; consider temporal downsampling to match actual acquisition rate and avoid speed overestimate on frame jumps.
- 2026-03-09 (HITL): Q1 **A** (metrics/appendix Δt only; pose keeps every stored frame). Q2 prefer AnyMaze timestamps if recoverable (user will look); else wall duration ÷ `n_frames`. Q3 **C** — don’t block pose smoke; document bias; optional effective-fps note on Test 1.
- 2026-03-11 (HITL): User chose **A** for metrics path: collapse bit-identical consecutive poses and use **accumulated Δt = N/f_s** for the movement step (Test1: ~39% exact duplicate pose steps; raw video pixels identical on those plateaus). Complements (does not replace) AnyMaze stamp recovery for true drops between *different* frames.

## Answer

**Verdict:** Timing fix lives in **metrics / appendix**, not by thinning the video for SA. Pose (and smoke overlays / likelihood) use **every stored frame**.

**EHRAM / radial-arm default (implemented):** For ambulation speed and bout timing, **collapse bit-identical consecutive XY** and set per-step  
`Δt = (frame_index[k+1] − frame_index[k]) / fps`  
(`maze.pipeline.metrics.frame_timing`, wired in `process_trial` when `arena_type == radial_arm`). Trial attr `speed_dt_mode=duplicate_collapse`. Circular/VAST stay `uniform_fps`.

**Clock source (still open for true drops):** Prefer **AnyMaze / acquisition timestamps** if recoverable. Fallback: container/`fps` with duplicate collapse above; optional effective fps ≈ wall-clock duration ÷ `n_frames` for duration checks. Fixed keep-every-*k* downsample without a clock is not the primary contract.

**Vs ticket 07:** Soft gate — pose smoke proceeds; **do not publish smoke “speeds” at fake 30 fps** without `duplicate_collapse`. Runbook documents the drop/hold bias.
