# EHRAM mask contract

Type: grilling  
Status: resolved  
Blocked by: 09  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

What exactly do we **black out** before SA-TVM detect/pose on EHRAM video?

Decide among (or refine): outside entire arena; hub+arms only; include/exclude hole; cables/LEDs/extra-maze clutter; per-trial calib vs session template. Default lean from charting: mask to **projected RAM template** (center + eight arms from trial/H5 calib) as a pre-process derived video; AABB-only is not enough.

Informed by [EHRAM mask vs OF floor-quad](09-ehram-mask-vs-of-floor-quad.md).

## Comments

- 2026-03-09 (HITL): Q1 **A** (hub + eight arms walkable; outside black; holes per existing RAM walkable). Q2 **A** (per-trial H5 / `global_template` / trial calib). Q3 **yes** (derived masked mp4, same frame size, SA `cropping=None`).
- 2026-03-09 (smoke): Escape-hole **cutouts misaligned** on Test 1; default smoke mask **leaves holes lit** (`--cut-holes` opt-in). Hypothesis: SA ignores hole covers better than SLEAP; cutting bad disks may hurt more than help.

## Answer

**Verdict:** Black out everything outside the projected **hub + eight arms** walkable mask. Do **not** use a convex outer disk or full-frame + AABB-only — inter-arm clutter/LEDs/cables must stay dark.

**Holes (smoke refinement):** Prefer **leaving escape holes lit** when `escape_holes` disks are misaligned on archival video (Test 1). Opt-in `--cut-holes` restores RAM-walkable hole subtraction. Revisit once calib/hole alignment is trustworthy.

**Calib:** Prefer **per-trial** geometry from H5 / `global_template` / trial calib (`template_center`, rotation, `px_per_cm`, etc.) via the OEM projected-region path. Session-wide single template is not the default.

**Delivery:** Pre-process a **derived masked mp4** (outside → zero; **same frame size** so keypoints stay in original camera coords). Run SA-TVM with **`cropping=None`** — same pattern as OF frailty, different polygon source.
