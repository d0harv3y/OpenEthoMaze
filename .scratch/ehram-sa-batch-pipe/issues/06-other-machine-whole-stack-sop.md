# Other-machine whole-stack SOP outline

Type: grilling  
Status: resolved  
Blocked by: 04, 05  

Parent: [EHRAM SA batch pipe map](../map.md)

## Question

Agree the **other-machine SOP outline**: what to install (OEM `uv sync --extra lab`, DeepLabCut checkout, WSL kpMS if GPU), what artifacts to copy (ladder-D snapshot, detector weights, scripts under `ehram_sa_tvm_repose/`), and the ordered pipeline from raw video → new dated H5 → kpMS pose-only fit/apply.

## Answer

### Machine / code layout

- **OEM:** git clone after push/pull (same repo as this workstation).
- **DeepLabCut:** sister folder, **stock clone of the remote** (not a private fork of this laptop’s DLC tree).
- **Data:** different path — configure via `maze/pipeline/paths_local.py` (from example); never bake lab drive letters into `maze/`.
- **Hardware (this target):** ~128 GB RAM, 24 GB VRAM, up to 32 workers — size Torch batches and CPU parallelism accordingly.
- **`ehram_sa_tvm_repose/out/` is gitignored** (`*/out/`). Ephemeral QC/train trees do **not** travel via git. Scripts/docs under `ehram_sa_tvm_repose/` (outside `out/`) do.

### Install

1. Clone OEM → `uv sync --extra lab`.
2. Clone stock DeepLabCut beside OEM; use the editable / `PYTHONPATH` pattern documented in the SA-TVM runbook (ticket **07**).
3. Set `paths_local` for `DATA_DIR` / `DATA_DIRS` and dated output H5 name.

### Compute policy (full stack on Windows)

- **GPU (Torch):** detector, SA-TVM / DLC pose, and anything else that is Torch-native.
- **CPU:** kpMS fit/apply — prefer **parallelism over WSL GPU**. With this RAM, many files/workers in parallel is the default plan.
- **WSL2 GPU kpMS:** interesting race later; **out of scope** for this SOP. Not a day-1 blocker. Do not treat WSL as the required path to call the stack “done.”

### Weights / models (handoff)

Live under **`inputs/models/`**. **Configs + README** survive push/pull; large **`*.pt` are not git-tracked** (GitHub 100 MB limit). Copy the weight files from the **school/lab network** mirror of `inputs/models/` (optional Hugging Face upload later).

| Bundle | Role |
|--------|------|
| `inputs/models/sa_tvm_ladder_d/` | Ladder-D pose `snapshot-best-050.pt` (+ infer yaml in git) |
| `inputs/models/detector_<winner>/` | Spike-winning detector `.pt` (after ticket 04 run) |

See **`inputs/models/README.md`**. Do **not** use gitignored `out/` as the handoff channel.

### Ordered pipeline

1. Stage / discover raw videos (machine-local data root).
2. **Detect / box** — spike winner; **SLEAP fixed-130** optional rat fallback when `.slp` present / detector weak.
3. Profile **fixed n×n** crop on detector center (rat 130; mouse N per spike).
4. **Ladder-D SA-TVM pose** (GPU).
5. Land **`tracking/pose`** with `pose_source=superanimal_topviewmouse` into new **`ehram_results_sa_tvm_<YYYYMMDD>.h5`** — never overwrite archival `ehram_results.h5`.
6. OEM **Analyze** — H5 pose-primary; ambulation primary = pose-derived `spot` (contract 05).
7. **kpMS pose-only** fit/apply on that H5 (**CPU**, parallelize).

Mask optional after detector QC. Expand this outline into runbook + smoke commands in ticket **07**.
