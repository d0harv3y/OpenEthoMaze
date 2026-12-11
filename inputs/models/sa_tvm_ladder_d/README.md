# SA-TVM ladder D pose checkpoint

| Field | Value |
|-------|--------|
| Files | `snapshot-best-050.pt` (**lab share / local only — not in git**), `pytorch_config.yaml` (tracked) |
| SuperAnimal | `superanimal_topviewmouse` (HRNet-w32 pose head) |
| Train story | Manual SA labels + DLC memory-replay; SLEAP-aligned boxes; fixed **130×130** crops (640×480 EHRAM rats) |
| Project (train machine) | `ehram_sa_tvm_D-oem-2026-12-09`, shuffle **3** |
| QC (this laptop) | Test1 spot-chain @0.5 ≈ **99.9%**; unseen Test184 ≈ **99.1%** |
| Infer | Pose-**only** with external boxes (`smoke_sleap_bbox_pose.py --mode finetune --fine-tune-pose <this snapshot>`) |
| Not included | Full DLC project / memory-replay corpus (gitignored `out/`) |

Place `snapshot-best-050.pt` next to this README (same folder) from the school
network copy of `inputs/models/`. Optional later: Hugging Face upload of the
same file; document the repo id here when that happens.

Mouse: use profile fixed-side **N** (spike measures; prior ~290 at 1440×1080). Do not assume rat-130.
