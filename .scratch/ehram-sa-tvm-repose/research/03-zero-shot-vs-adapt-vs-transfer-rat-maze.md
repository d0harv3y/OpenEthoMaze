# Research — Zero-shot vs video_adapt vs transfer for top-down rat maze

Ticket: [Zero-shot vs video_adapt vs transfer for top-down rat maze](../issues/03-zero-shot-vs-adapt-vs-transfer-rat-maze.md)

**Sources (primary):**

- DLC Model Zoo docs: `DeepLabCut/docs/ModelZoo.md`
- DLC API: `deeplabcut.modelzoo.video_inference.video_inference_superanimal` (`DeepLabCut/deeplabcut/modelzoo/video_inference.py`)
- DLC examples: `examples/testscript_superanimal_adaptation.py`, `examples/testscript_superanimal_transfer_learning.py`
- OEM OF SuperAnimal handoff: `docs/handoffs/2026-10-29-superanimal-of-frailty.md`
- OEM roadmap OF frailty path: `docs/roadmap.md` § Open-field frailty
- Lab DLC-notes vault: `DeepLabCut/scratch/docs/DLC-notes/` (`MODEL-ZOO.md`, `nouns/Video Adapt.md`, `nouns/Transfer vs Fine-tune.md`, `frailty/Second Mouse Steal.md`, `api/video_inference_superanimal.md`, `modelzoo/TopViewMouse.md`)
- Prior rat/maze SA ladder note: `of_rear_classifier/docs/RAT_SA_VIDEO_ADAPT.md`
- Wayfinder map: `.scratch/ehram-sa-tvm-repose/map.md`

Acronyms: **SA-TVM** = SuperAnimal–TopViewMouse; **DLC** = DeepLabCut; **OEM** = OpenEthoMaze; **OF** = open field; **EHRAM** = elevated / IMPRESS radial-arm ethology cohort; **SLEAP** = Social LEAP Estimates Animal Poses; **AABB** = axis-aligned bounding box; **QC** = quality control.

## Three distinct mechanisms (do not conflate)

| Mode | What it is | Uses SLEAP? | Needs click labels? | Starts from |
|------|------------|-------------|---------------------|-------------|
| **Zero-shot** | Stock SA-TVM detector + pose on your video (`video_adapt=False`) | No | No | Zoo checkpoints |
| **`video_adapt`** | Zero-shot → high-confidence **pseudo-labels** → short detector+pose train on **one** video → re-infer (`*_after_adapt`) | No | No | Zoo checkpoints + **its own** zero-shot pseudos |
| **Fine-tune / transfer** | DLC project train with SA weight init (`build_weight_init` + `train_network`) | Yes, if remapped SLEAP becomes the training set | No if SLEAP remapped; yes if manual | Zoo backbone; same 27-kpt head (**fine-tune**) or new decoder (**transfer**, `superanimal_transfer_learning=True` / `with_decoder=False`) |

Hot conflations already logged in DLC-notes: “fine-tune SuperAnimal” is often used for any of the three; “video adaptation” now adapts **both** detector and pose on the PyTorch path.

### Official roles (DLC)

- **SA-TVM** is trained for **lab mice**, top-view (`ModelZoo.md`, API docstring: “aims to work across lab mice…”). Excellent **zero-shot** is claimed for that class; rats are a **species + morphology** shift, not just lighting.
- **`video_adapt`**: docs pitch it for **pixel-statistics / brightness** domain shift and **jitter** reduction; “one video… generalizes to all videos that are similar” (API + Ye et al. 2024 citation in code). Defaults: `pseudo_threshold=0.1`, `bbox_threshold=0.9`, `detector_epochs=4`, `pose_epochs=4`. Higher `pseudo_threshold` = more aggressive filtering of low-confidence pose during adapt.
- **Transfer vs fine-tune** (`ModelZoo.md`): `superanimal_transfer_learning=True` → new decoding layer (any keypoint count); `False` → fine-tune requiring the **matching** keypoint count (SA-TVM = **27**). Remapped SLEAP into native SA-TVM 27 → prefer **fine-tune** (same head), not a new decoder, unless you deliberately keep a different skeleton.

### What `video_adapt` explicitly does *not* do

From OEM OF handoff + DLC-notes:

- Does **not** add missing anatomy (no paws on TVM).
- Does **not** teach identity / “prefer my arena” (second-mouse / cable steal → mask / `max_individuals` / geometry pick first).
- Does **not** consume SLEAP or your fine-tuned weights in the stock path: adapt always **re-zero-shots** `videos[0]` for the pseudo COCO set unless you pass customized checkpoints into a separate workflow.
- Therefore: adapt after a failed fine-tune is an **alternate branch from zoo weights**, not “continue training the failed C run.”

## What OEM OF experience implies (mice vs rats)

**Mice / OF frailty (shipped path):** mask outside floor polygon → **zero-shot only** (`video_adapt=False`). Smoke on `Test 1` was usable (~5% low-likelihood frames on center/nose; shoulders weaker than hips). Roadmap keeps adapt off for the cohort. Mouse plug-in for this EHRAM map should mirror that: **expect zero-shot** under the same factory + mask + spot contract.

**Rats / EHRAM (this map):** SA-TVM is still the factory (overhead 27-node contract), but species mismatch means **zero-shot is a QC baseline, not a production claim**. Prior lab note `RAT_SA_VIDEO_ADAPT.md` already treated adapt as a no-click path for Sturman-faithful 27-kpt pose and recommended `pseudo_threshold=0.3` (stricter than DLC’s 0.1) because rat/maze zero-shot produces junk that would poison pseudos. Map ladder preference: **remapped SLEAP fine-tune (C) over trusting zero-shot/`video_adapt`**.

Poor-quality top-down rat EHRAM stacks several shifts at once: species, maze clutter (arms/LEDs/cables), foreshortening, and often weak contrast — worse than OF mouse diamond after a good mask.

## Ladder for the runbook (rats)

Order of operations, not equal alternatives:

1. **Mask / FOV first** (EHRAM pose-zone mask; AABB `cropping` only as loose outer bound). Detector steal and wall-glued keypoints are preprocess failures — do not “train them away” with adapt (OF handoff / Second Mouse Steal card).
2. **Zero-shot smoke** on a short masked seed → labeled overlay + likelihood summary. **Expected: fail QC for rats.** Still mandatory: it defines the baseline and tells you whether any high-confidence anatomy exists at all.
3. **Fine-tune / transfer from remapped SLEAP (C)** — preferred production step when paired `.slp` exists. Supervised signal on *your* animal + arena beats self-training on mouse-model guesses.
4. **`video_adapt` (secondary)** — only under the decision criteria below.
5. **Manual SA-TVM labels (D)** — when C fails for label/anatomy reasons, or adapt is ineligible / also fails.

Mouse plug-in: stop after (1)–(2) if QC passes; skip C/adapt unless collaborator video fails the same gates.

## When is `video_adapt` worth trying *after* fine-tune (C) fails?

**Worth a try** only if **all** of the following hold:

1. **C’s failure mode is not “wrong anatomy taught by bad labels.”** If remapped SLEAP aliases are wrong, limbs are systematically off, or the train set taught wall/cable as body — fix the alias map / sampling / escalate to **manual D**. Adapt will not unlearn that; it never saw those SLEAP labels anyway.
2. **Zero-shot on a masked adapt seed still shows sparse-but-plausible anatomy** on the keypoints you care about (ears / hips / midsides / nose–tail chain): overlays look like a rat, not maze geometry, on frames that clear a **strict** confidence gate. Lab precedent: start `pseudo_threshold≈0.3` for rat/maze (not 0.1). If almost nothing survives that gate, adapt has no clean teacher → skip to D.
3. **Residual problem looks like DLC’s stated adapt use-case:** brightness / floor texture / mild jitter / camera stats, or “detector OK but pose noisy,” on videos **similar** to one short local adapt seed — not a new species head, not missing bodyparts, not interloper identity.
4. **Mask and `max_individuals` are already correct** on that seed. Adapt does not fix FOV steal.
5. You treat adapt as a **cheap negative experiment** (one short local seed, 4/4 epochs first, QC `*_after_adapt` overlay) with a hard stop: if after_adapt is not clearly better than zero-shot *and* not competitive with the failed C overlays on the same gates → **stop; go to D**. Do not overnight-batch adapt weights that failed the seed gate.

**Skip adapt → go straight to manual SA labels (D)** when:

- Zero-shot is **systematically** wrong (parts on walls/LEDs, collapsed/swapped skeleton, detector misses the animal after mask).
- C failed because remapped SLEAP is too dirty / wrong skeleton to supervise 27-node SA (map fog: “remapped SLEAP limbs too dirty”).
- You need keypoints or behaviors SA-TVM cannot express (paws, etc.) — wrong factory/skeleton, not an adapt knob.
- Failure is multi-animal / identity (raise `max_individuals` + geometry; not adapt).

**Do not prefer adapt over C** when usable remapped SLEAP exists. Adapt’s teacher is the mouse foundation model’s zero-shot; C’s teacher is your lab’s pose (even if partial). For rats, that asymmetry is the reason the map ranks C above adapt.

## Runbook decision criteria (compact)

Copy into the eventual runbook:

```text
RATS / EHRAM (poor top-down):
  mask → zero-shot QC baseline (expect fail)
       → fine-tune from remapped SLEAP (C)
       → if C fails:
            if zero-shot seed has plausible high-likelihood kpts
               AND failure looks like appearance/jitter (not anatomy/labels/steal):
                 try video_adapt once on short LOCAL seed
                 (pseudo_threshold≥0.3, epochs 4/4, separate EHRAM vs ELE)
                 gate after_adapt overlay → batch only if pass
            else:
                 manual SA-TVM labels (D)
       → never use adapt to fix mask/steal/paws/wrong aliases

MICE plug-in (same mask/spot/SA-TVM contract):
  mask → zero-shot (expect pass, OF frailty precedent)
       → escalate only if QC fails (then same ladder as rats)
```

### Practical knobs (from DLC + lab note)

| Knob | Rat EHRAM start | Note |
|------|-----------------|------|
| `video_adapt` | False until C path tried or adapt criteria met | One adapt video; similar videos only |
| `pseudo_threshold` | **0.3** (lab) | DLC default 0.1 too loose for maze junk |
| `bbox_threshold` | 0.9 | Detector pseudo gate |
| `detector_epochs` / `pose_epochs` | 4 / 4 | Raise only if logs still climbing *and* seed QC improved |
| `max_individuals` | 1 | 2 + geometry only if FOV bleed |
| `cropping` | Prefer preprocess mask; AABB only as loose bound | Same crop for all videos in one call |
| Adapt seed location | Short **local** copy under dest | `pseudo_*` writes beside adapt video |

### QA gate before trusting any rung

Same spirit as `RAT_SA_VIDEO_ADAPT.md` and OF smoke: labeled overlay must show ears / hips / midsides anatomically plausible and **not** glued to maze walls; likelihood drops look like short gaps (interpolate), not structural miss. Exact numeric gates → sibling ticket [Pose QC pass/fail gates](../issues/06-pose-qc-pass-fail-gates.md).

## Bottom line

For poor-quality top-down **rat** EHRAM, treat zero-shot as the expected-fail baseline, **prefer SLEAP→SA fine-tune (C)**, and only try **`video_adapt` after C fails** when zero-shot still offers clean high-confidence pseudo teachers and the residual looks like appearance/jitter — never as a fix for species anatomy, bad remaps, or FOV steal. **Mouse** plug-in stays zero-shot-first like OF frailty.
