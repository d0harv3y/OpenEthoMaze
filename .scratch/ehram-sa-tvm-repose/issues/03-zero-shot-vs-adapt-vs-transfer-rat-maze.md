# Zero-shot vs video_adapt vs transfer for top-down rat maze

Type: research  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

For **poor-quality top-down rat EHRAM** video, what do DLC SuperAnimal docs and prior OEM open-field SuperAnimal experience imply about:

1. Zero-shot SA-TVM (expected weak — still the QC baseline)
2. `video_adapt` (self-supervised; does not use SLEAP)
3. Transfer / fine-tune from remapped SLEAP (preferred ladder step C)

When is (2) worth trying **after** (3) fails? Summarize decision criteria for the runbook — not a full training run.

## Comments

## Answer

**Rats:** SA-TVM is a **mouse** top-view foundation model — zero-shot is the expected-fail **QC baseline**, not production. Prefer **fine-tune from remapped SLEAP (C)** (same 27-kpt head). `video_adapt` is a separate zoo→pseudo-label branch that does **not** use SLEAP or your failed C weights; DLC intends it for brightness/jitter domain shift on videos similar to one adapt seed.

**Try adapt after C fails only if** mask/`max_individuals` are already correct, zero-shot on a masked seed still shows **sparse-but-plausible** anatomy above a **strict** gate (`pseudo_threshold≈0.3`), and the residual looks like appearance/jitter — not wrong anatomy, dirty remaps, or FOV steal. One short local seed; hard-stop if `*_after_adapt` is not clearly better. Otherwise → **manual SA labels (D)**. Never prefer adapt over C when usable remapped SLEAP exists.

**Mice plug-in:** same mask/spot/SA-TVM contract; **expect zero-shot** (OF frailty precedent: mask → `video_adapt=False`).

Runbook ladder + criteria: [research/03-zero-shot-vs-adapt-vs-transfer-rat-maze.md](../research/03-zero-shot-vs-adapt-vs-transfer-rat-maze.md).
