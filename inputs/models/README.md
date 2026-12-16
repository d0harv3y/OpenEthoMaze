# Model bundles (handoff index)

Usable checkpoints for OEM push/pull **metadata** (README, configs). Large
`.pt` / weight files are **not** git-tracked (GitHub’s 100 MB blob limit;
ladder-D snapshot is ~113 MB).

**Where weights live today:** keep a full copy of `inputs/models/` (including
`*.pt`) on the **school / lab network share**. Other machine: copy or symlink
that tree into the clone’s `inputs/models/` before pose infer.

**Later (optional):** upload the same bundles to **Hugging Face** Hub and pin
revision in this README — we already have an HF account; not required for the
pose-only other-machine day.

Ephemeral train/QC trees stay under gitignored `ehram_sa_tvm_repose/out/` —
do **not** treat `out/` as the handoff channel.

Acronyms: **OEM** = OpenEthoMaze; **SA-TVM** = SuperAnimal–TopViewMouse;
**DLC** = DeepLabCut; **SLEAP** = Social LEAP Estimates Animal Poses;
**FRCNN** = Faster R-CNN; **YOLO** = You Only Look Once; **HF** = Hugging Face.

| Bundle | What | Origin | Use |
|--------|------|--------|-----|
| `combo_mazes_1/`, `forKesnerDemo/`, `old model/` | SLEAP maze pose (legacy) | Prior lab training | Acquisition / legacy SLEAP paths |
| [`sa_tvm_ladder_d/`](sa_tvm_ladder_d/) | SA-TVM **27** pose (ladder D) | Memory-replay + fixed-130 SLEAP boxes; shuffle 3 `snapshot-best-050.pt` (2026-12-09) | Pose-only infer after boxes; rat crop **130×130** — **`.pt` from lab share** |
| [`kesner_mouse_yolov8n/`](kesner_mouse_yolov8n/) | YOLO (`yolov8n`) mouse box detector | Human-labeled Kesner-lab 1440×1080 EHRAM mouse frames (`best.pt`, ~5.95 MB, 2026-12-15) | Natural mouse boxes → stock zero-shot SA-TVM pose (`run_full_stack.ps1`) — **`.pt` from lab share** |
| `detector_<winner>/` | *(pending)* rat spike-winning detector | Ticket 04 FRCNN FT vs YOLO | No-SLEAP rat box source; then fixed n×n → ladder-D pose |

Other-machine SOP: [`.scratch/ehram-sa-batch-pipe/issues/06-other-machine-whole-stack-sop.md`](../../.scratch/ehram-sa-batch-pipe/issues/06-other-machine-whole-stack-sop.md).  
Runbook: [`ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md`](../../ehram_sa_tvm_repose/docs/SA-TVM-repose-runbook.md).
