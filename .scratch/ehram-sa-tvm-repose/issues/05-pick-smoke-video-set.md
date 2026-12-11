# Pick smoke video set

Type: task  
Status: resolved  
Blocked by:  

Parent: [EHRAM SA-TVM re-pose map](../map.md)

## Question

Choose **1–3 rat** videos from `Desktop/ehram/IMPRESS_ehram_standard format` spanning quality (**good / typical / terrible**), with absolute paths, paired SLEAP sidecar paths, and a one-line why for each.

This unblocks smoke inference; it is not itself a pose decision.

## Comments

- 2026-03-09 (HITL): Expand beyond 1–3 quality tiers → **two per cohort** + **a couple habituation**. Ticket **07** minimum stays **B** = start with **Test 1** only. Also raised AnyMaze/PC frame-drop → temporal timing (see sibling ticket).
- 2026-12-10 (HITL): **Test 232 / C2-B has no animal** — 3215 retired mid-study; AnyMaze schedule slot still allocated → short empty recording. Quarantined from ladder-D pack; not for SA pose work. Prefer another Cohort 2 recovery animal if we need that contrast later.

## Answer

**Root:** `C:\Users\d0harv3y\Desktop\ehram\IMPRESS_ehram_standard format\`  
Each stem below has verified triad: `.mp4` + `.h5.slp` + `.predictions.slp`.

### Smoke library (breadth)

| Slot | Stem | Folder | Why |
|------|------|--------|-----|
| C1-A | `Test 1` | `EHRAM Cohort 1 DARPA videos` | Research seed; alias/fine-tune checks already used this |
| C1-B | `Test 100` | `EHRAM Cohort 1 DARPA videos` | Second Cohort 1 clip; large file / longer session texture |
| C2-A | `3215 SD Day 12-11-25 (Test 176)` | `EHRAM Cohort 2 DARPA videos` | Cohort 2 SD named trial |
| C2-B | `3215 Recovery Day 12-12-25 (Test 232)` | `EHRAM Cohort 2 DARPA videos` | **EXCLUDE — no animal.** 3215 retired before study end; AnyMaze slot still allocated → experimenter filmed a few empty seconds so the schedule stayed intact. (~1.5 MB; SLEAP empty.) Keep on disk as a schedule artifact only. |
| C3-A | `3241 Training Day1 12-15-25 (Test 12)` | `EHRAM Cohort 3 videos` | Cohort 3 training |
| C3-B | `3229 SD Day 12-18-25 (Test 202)` | `EHRAM Cohort 3 videos` | Hard/eww-adjacent SD clip (also had `.backup` under `eww/`) |
| Hab-A | `3229 Trial 1 12-12-25 Hab (Test 79)` | `EHRAM Habituation FINAL videos` | Habituation Trial 1 |
| Hab-B | `3230 Trial 1 12-12-25 Hab (Test 80)` | `EHRAM Habituation FINAL videos` | Second animal habituation |

Absolute example:  
`…\EHRAM Cohort 1 DARPA videos\Test 1.mp4`  
`…\EHRAM Cohort 1 DARPA videos\Test 1.h5.slp`  
`…\EHRAM Cohort 1 DARPA videos\Test 1.predictions.slp`

### Ticket 07 execution minimum

**B:** run zero-shot + tiny fine-tune smoke on **`Test 1` first**. Expand to the rest of the library only if results look unrealistically clean or after mask/timing contracts land.

### Related (not closed here)

AnyMaze/PC lag → dropped frames vs nominal 30 fps → speed / dt bias: [AnyMaze frame drops and temporal rate](11-anymaze-frame-drops-temporal-rate.md).
