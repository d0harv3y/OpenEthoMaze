# Code availability — Parks / rearing claim

**Status:** draft plan (circle back at publication). Not a public release yet.  
**Claim this package must support:** Parks/Whitehead video FI items + Sturman-style rearing frequency on the HuT aged open-field cohort.

Related: [INFO_of_frailty_metrics.md](data_dictionaries/INFO_of_frailty_metrics.md), [INFO_of_rear_classifier.md](data_dictionaries/INFO_of_rear_classifier.md), [METHODS (dryrun)](../of_rear_classifier/runs/frailty_pi_dryrun/METHODS_sturman_of_rear.md), [research notes](research/rodent_frailty_index_features.md).

---

## Ship (minimum)

| Piece | Where (today) | Public form |
|-------|----------------|-------------|
| Ambulation / Parks scalars | `maze/pipeline/open_field/features.py` | tagged source + `uv.lock` |
| Dual export | `maze/cli/of_frailty_export.py`, `…/frailty_export.py` | same; console `maze-of-frailty-export` |
| Rearing MLP train / transfer / fine-tune / SmoothLabel | `of_rear_classifier/` | same package (or thin extractable tree) |
| Transplantable methods | `METHODS_sturman_of_rear.md` (from `METHODS_BLURB`) | beside tables |
| Label tables | squishware exports / bout CSVs for fine-tune set | de-identified CSV (+ scorer ids) |
| Pose or features for labeled set | SA-TVM H5 or derived feature matrices | controlled access if video too large |
| Sturman public train path | their released OF annotations | cite + download URL; do not vend illegally |

**Out of this package:** DAQ GUI, local-service, kpMS campaigns, AnyMaze workbook redistribution, full raw mp4 corpus (unless PI opts in).

**Labeling UI (squishware):** not required for the Parks/rearing *numbers*. Add only if HITL tooling is a claimed contribution or a second scorer must finish in the same app.

---

## Data tiers

1. **Public** — Sturman open OF labels; this code; methods; synthetic/tiny fixtures for CI.
2. **Cohort analysis** — fine-tune label CSVs; session tables (`oem_parks_fi_session.csv`, `oem_of_full_session.csv`); `params.json`; global `px_per_cm`.
3. **Controlled** — pose H5 / video under lab or repository access rules.

License TBD with PI (code often MIT/Apache-2.0; data often CC-BY or controlled).

---

## Regenerate (Parks + rearing export)

Lab paths stay CLI args. After second-scorer fine-tune locks the recipe tag:

```powershell
# From OpenEthoMaze root (needs: uv sync --extra dev; OpenCV + tables for H5)
uv run maze-of-frailty-export `
  --out-dir <export_run_dir> `
  --rear-bout-csv <bout_detail_smooth5.csv> `
  --pred-tag pooled_ft_fill --post smooth_5 `
  --sample-key-xlsx <sample_key.xlsx> `
  --behavior-xlsx <AnyMaze_behavior.xlsx> `
  --h5-dir <Open Field - superanimal> `
  --video-dir <Open Field - mp4> `
  --quad-csv <floor_quads.csv> `
  --modes a,b --allow-review
```

Expect: Open field R/S rearing columns (copy only); `oem_parks_fi_session.csv`; `oem_of_full_session.csv`; methods + `params.json`. Scale = cohort-median `px_per_cm` unless `--px-per-cm` is set.

Dryrun reference layout: `of_rear_classifier/runs/frailty_pi_dryrun/`.

---

## Release checklist (when circling back)

1. Freeze recipe tag (FT mask, SmoothLabel ±5, move knobs, global `px_per_cm`).
2. Git tag analysis release → Zenodo (or journal-required host) DOI.
3. One short README: install → Sturman open train → HITL labels → fine-tune → export command above.
4. Deposit tier-2 label tables + regenerate outputs that match the paper tables.
5. Cite Sturman et al. 2020, Parks 2012, Whitehead 2014, Ye et al. 2024 (SuperAnimal).
6. Confirm with PI: license, whether labeler ships, video access statement.

**Done when:** an outsider with the DOI bundle can rebuild Parks FI + rearing frequency tables without lab tribal knowledge (paths provided as args or env, not hardcoded).
