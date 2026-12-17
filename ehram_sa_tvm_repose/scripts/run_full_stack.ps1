<#
.SYNOPSIS
Full-stack EHRAM SA-TVM runner for the workstation (Windows PowerShell).

.DESCRIPTION
Chains:
  1. yolo       : Natural YOLO boxes on each mouse cohort (OEM venv, GPU, skip-existing)
  2. mouse_pose : Stock zero-shot SA-TVM pose on all mouse cohorts (DLC CUDA venv, GPU, skip-existing)
  3. rat_land   : Land rat SA-TVM pose into dated rat H5 + OEM Analyze + rat manifest CSV
  4. mouse_land : Land mouse SA-TVM pose + EHRAM_manifest.csv metadata into dated mouse H5 + mouse manifest CSV
  5. rat_kpms          : Pose-only kpMS fit + apply on dated rat H5 (sturman13 13-keypoint preset by default, matched 1:1 with mouse)
  6. rat_sturman_bouts : 40-D Sturman skeleton bout feature CSV aligned to rat kpMS results_apply.h5
  7. mouse_kpms        : Pose-only kpMS fit + apply on dated mouse H5 (sturman13 13-keypoint preset by default, matched 1:1 with rat)
  8. mouse_sturman_bouts: 40-D Sturman skeleton bout feature CSV aligned to mouse kpMS results_apply.h5

IMPORTANT:
  - Uses OEM .venv\Scripts\python.exe directly (NOT `uv run --extra ...`) so uv never
    strips extras mid-run. Before running, sync OEM once with:
        uv sync --extra yolo --extra kpms --extra dev
  - Never overwrites archival `ehram_results.h5`.
  - Every step is resumable (skip-existing) and fails fast on non-zero exit code.
  - MouseCohorts accepts semicolon-separated NAME=VIDEO_DIR entries (e.g.
    "Coh1=D:\ehram\...\Coh1;Coh2=D:\ehram\...\Coh2;Coh4=D:\ehram\...\Coh4").

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File ehram_sa_tvm_repose\scripts\run_full_stack.ps1 `
    -MouseCohorts "Coh1=C:\Users\d0harv3y\Desktop\ehram\EHRAM_KesnerLab_Vids_for_DOH\Coh1;Coh2=C:\Users\d0harv3y\Desktop\ehram\EHRAM_KesnerLab_Vids_for_DOH\Coh2;Coh4=C:\Users\d0harv3y\Desktop\ehram\EHRAM_KesnerLab_Vids_for_DOH\Coh4" `
    -MouseManifest "C:\Users\d0harv3y\Desktop\ehram\EHRAM_KesnerLab_Vids_for_DOH\EHRAM_manifest.csv" `
    -RatPoseRoot "C:\Users\d0harv3y\Desktop\ehram\IMPRESS_ehram_standard format\batch_pose" `
    -RatVideoRoot "C:\Users\d0harv3y\Desktop\ehram\IMPRESS_ehram_standard format" `
    -ResultsDir "outputs\ehram_full_stack_20261216"
#>

[CmdletBinding(PositionalBinding = $false)]
param(
    [string]$OemRoot = "",
    [string]$DlcPython = "",
    [string]$YoloWeights = "",
    [string[]]$MouseCohorts = @(),
    [string]$MouseManifest = "",
    [string]$MouseBoxesOutRoot = "",
    [string]$RatPoseRoot = "",
    [string]$RatVideoRoot = "",
    [string]$RatTrialNs = "",
    [string]$ResultsDir = "",
    [string]$DateTag = "",
    [int]$Limit = 0,
    [int]$PoseBatchSize = 8,
    [double]$MouseMinBoxSide = 24.0,
    [int]$KpmsMaxTrials = 300,
    [int]$KpmsStage1Iters = 0,
    [int]$KpmsStage2Iters = 0,
    [int]$KpmsApplyIters = 50,
    [string]$RatKpmsBodyparts = "sturman13",
    [int]$RatKpmsLatentDim = 10,
    [double]$RatKpmsConfThreshold = 0.3,
    [string]$MouseKpmsBodyparts = "sturman13",
    [int]$MouseKpmsLatentDim = 10,
    [double]$MouseKpmsConfThreshold = 0.3,
    [int]$RandomSeed = 42,
    [switch]$NoQc,
    [string[]]$SkipSteps = @(),
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $OemRoot) {
    $OemRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
}
if (-not $DlcPython) {
    $DlcPython = Join-Path (Split-Path $OemRoot -Parent) "DeepLabCut\.venv\Scripts\python.exe"
}
if (-not $YoloWeights) {
    $YoloWeights = Join-Path $OemRoot "inputs\models\kesner_mouse_yolov8n\best.pt"
}
if (-not $RatTrialNs) {
    $RatTrialNs = Join-Path $OemRoot "inputs\trial_ns.csv"
}
if (-not $DateTag) {
    $DateTag = Get-Date -Format "yyyyMMdd"
}
if (-not $ResultsDir) {
    $ResultsDir = Join-Path $OemRoot "outputs\ehram_full_stack_$DateTag"
}
if (-not $MouseBoxesOutRoot) {
    $MouseBoxesOutRoot = Join-Path $OemRoot "ehram_sa_tvm_repose\out\batch_pose_mouse_cohorts"
}

$OemPython = Join-Path $OemRoot ".venv\Scripts\python.exe"
$ScriptsDir = Join-Path $OemRoot "ehram_sa_tvm_repose\scripts"

$SkipSet = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
foreach ($raw in $SkipSteps) {
    foreach ($s in ($raw -split "[;,]")) {
        $t = $s.Trim()
        if ($t) { [void]$SkipSet.Add($t) }
    }
}

function Invoke-Step {
    param(
        [string]$StepName,
        [string]$Exe,
        [string[]]$CmdArgs
    )
    Write-Host "`n==================== [$StepName] ====================" -ForegroundColor Cyan
    Write-Host ("  " + $Exe + " " + ($CmdArgs -join " "))
    if ($DryRun) {
        Write-Host "  [DRY RUN]" -ForegroundColor Yellow
        return
    }
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & $Exe @CmdArgs
    $rc = $LASTEXITCODE
    $sw.Stop()
    if ($rc -ne 0) {
        throw "Step '$StepName' failed with exit code $rc after $([math]::Round($sw.Elapsed.TotalSeconds, 1))s."
    }
    Write-Host ("  OK [$StepName] in " + [math]::Round($sw.Elapsed.TotalSeconds, 1) + "s") -ForegroundColor Green
}

function Parse-CohortSpecs {
    param([string[]]$Specs)
    $parsed = @()
    foreach ($raw in $Specs) {
        foreach ($spec in ($raw -split ";")) {
            $trimmed = $spec.Trim()
            if (-not $trimmed) { continue }
            if ($trimmed -notmatch "^([^=]+)=(.+)$") {
                throw "Invalid -MouseCohorts entry '$trimmed' (expected NAME=PATH, e.g. Coh1=D:\data\Coh1)"
            }
            $parsed += [pscustomobject]@{
                Name = $Matches[1].Trim()
                Path = $Matches[2].Trim()
            }
        }
    }
    return $parsed
}

if (-not $DryRun) {
    if (-not (Test-Path $OemPython)) {
        throw "Missing OEM python: $OemPython (run uv sync --extra yolo --extra kpms --extra dev)"
    }
    New-Item -ItemType Directory -Force -Path $ResultsDir | Out-Null
}

$ParsedMouseCohorts = @(Parse-CohortSpecs -Specs $MouseCohorts)

# Auto-detect EHRAM_manifest.csv next to first mouse cohort if -MouseManifest was omitted
if (-not $MouseManifest -and $ParsedMouseCohorts.Count -gt 0) {
    $cand = Join-Path (Split-Path $ParsedMouseCohorts[0].Path -Parent) "EHRAM_manifest.csv"
    if (Test-Path $cand) {
        $MouseManifest = $cand
    }
}

$RatH5 = Join-Path $ResultsDir "ehram_rat_sa_tvm_$DateTag.h5"
$RatCsv = Join-Path $ResultsDir "ehram_rat_sa_tvm_$DateTag.manifest.csv"
$RatKpmsDir = Join-Path $ResultsDir "kpms_rat"

$MouseH5 = Join-Path $ResultsDir "ehram_mouse_sa_tvm_$DateTag.h5"
$MouseCsv = Join-Path $ResultsDir "ehram_mouse_sa_tvm_$DateTag.manifest.csv"
$MouseKpmsDir = Join-Path $ResultsDir "kpms_mouse"

# --- 1) YOLO natural boxes for mouse cohorts ---
if (-not $SkipSet.Contains("yolo") -and $ParsedMouseCohorts.Count -gt 0) {
    if (-not $DryRun -and -not (Test-Path $YoloWeights)) {
        throw "Missing YOLO weights: $YoloWeights"
    }
    foreach ($c in $ParsedMouseCohorts) {
        $cohortOut = Join-Path $MouseBoxesOutRoot $c.Name
        $cmdArgs = @(
            (Join-Path $ScriptsDir "batch_yolo_bboxes.py"),
            "--data-dir", $c.Path,
            "--out", $cohortOut,
            "--weights", $YoloWeights,
            "--box-mode", "natural",
            "--device", "0"
        )
        if ($Limit -gt 0) { $cmdArgs += @("--limit", "$Limit") }
        Invoke-Step -StepName "yolo:$($c.Name)" -Exe $OemPython -CmdArgs $cmdArgs
    }
}

# --- 2) Stock zero-shot SA-TVM pose for mouse cohorts (DLC CUDA venv) ---
if (-not $SkipSet.Contains("mouse_pose") -and $ParsedMouseCohorts.Count -gt 0) {
    if (-not $DryRun -and -not (Test-Path $DlcPython)) {
        throw "Missing DLC python: $DlcPython"
    }
    foreach ($c in $ParsedMouseCohorts) {
        $cohortBoxes = Join-Path $MouseBoxesOutRoot $c.Name
        $cmdArgs = @(
            (Join-Path $ScriptsDir "batch_bbox_pose.py"),
            "--boxes-root", $cohortBoxes,
            "--data-dir", $c.Path,
            "--mode", "stock",
            "--min-box-side", "$MouseMinBoxSide",
            "--batch-size", "$PoseBatchSize",
            "--no-labeled"
        )
        if ($Limit -gt 0) { $cmdArgs += @("--limit", "$Limit") }
        Invoke-Step -StepName "mouse_pose:$($c.Name)" -Exe $DlcPython -CmdArgs $cmdArgs
    }
}

# --- 3) Rat: land SA-TVM pose + Analyze + export rat manifest CSV ---
if (-not $SkipSet.Contains("rat_land") -and $RatPoseRoot) {
    $cmdArgs = @(
        (Join-Path $ScriptsDir "land_and_analyze_ehram.py"),
        "--species", "rat",
        "--pose-root", $RatPoseRoot,
        "--trial-ns", $RatTrialNs,
        "--out-h5", $RatH5,
        "--manifest-csv", $RatCsv,
        "--analyze"
    )
    if ($RatVideoRoot) { $cmdArgs += @("--video-root", $RatVideoRoot) }
    if ($NoQc) { $cmdArgs += @("--no-qc") }
    if ($Limit -gt 0) { $cmdArgs += @("--limit", "$Limit") }
    Invoke-Step -StepName "rat_land_analyze" -Exe $OemPython -CmdArgs $cmdArgs
}

# --- 4) Mouse: land SA-TVM pose + EHRAM_manifest.csv metadata + Analyze (non-hab) + export mouse manifest CSV ---
if (-not $SkipSet.Contains("mouse_land") -and $ParsedMouseCohorts.Count -gt 0) {
    $cmdArgs = @(
        (Join-Path $ScriptsDir "land_and_analyze_ehram.py"),
        "--species", "mouse",
        "--out-h5", $MouseH5,
        "--manifest-csv", $MouseCsv,
        "--analyze"
    )
    if ($MouseManifest) { $cmdArgs += @("--mouse-manifest", $MouseManifest) }
    if ($NoQc) { $cmdArgs += @("--no-qc") }
    foreach ($c in $ParsedMouseCohorts) {
        $cohortBoxes = Join-Path $MouseBoxesOutRoot $c.Name
        $cmdArgs += @("--cohort", "$($c.Name)=$cohortBoxes")
    }
    if ($Limit -gt 0) { $cmdArgs += @("--limit", "$Limit") }
    Invoke-Step -StepName "mouse_land_analyze" -Exe $OemPython -CmdArgs $cmdArgs
}

# --- 5) kpMS pose-only fit + apply (Rats — sturman13 preset matched 1:1 with mouse by default; pass -RatKpmsBodyparts "" for all 27) ---
if (-not $SkipSet.Contains("rat_kpms") -and ($DryRun -or (Test-Path $RatCsv))) {
    $ratModel = "ehram_rat_sa_tvm_$DateTag"
    $fitArgs = @(
        "-m", "maze.kpms.fit",
        "--manifest-csv", $RatCsv,
        "--project-dir", $RatKpmsDir,
        "--model-name", $ratModel,
        "--max-trials", "$KpmsMaxTrials",
        "--random-seed", "$RandomSeed",
        "--balance-by", "sex,condition",
        "--no-enrich-labels",
        "--force-new"
    )
    if ($RatKpmsBodyparts) { $fitArgs += @("--use-bodyparts", $RatKpmsBodyparts) }
    if ($RatKpmsLatentDim -gt 0) { $fitArgs += @("--latent-dim", "$RatKpmsLatentDim") }
    if ($RatKpmsConfThreshold -gt 0) { $fitArgs += @("--conf-threshold", "$RatKpmsConfThreshold") }
    if ($KpmsStage1Iters -gt 0) { $fitArgs += @("--stage1-iters", "$KpmsStage1Iters") }
    if ($KpmsStage2Iters -gt 0) { $fitArgs += @("--stage2-iters", "$KpmsStage2Iters") }
    Invoke-Step -StepName "rat_kpms_fit" -Exe $OemPython -CmdArgs $fitArgs

    $applyArgs = @(
        "-m", "maze.kpms.apply",
        "--manifest-csv", $RatCsv,
        "--project-dir", $RatKpmsDir,
        "--model-name", $ratModel,
        "--num-iters", "$KpmsApplyIters",
        "--no-enrich-labels"
    )
    if ($RatKpmsBodyparts) { $applyArgs += @("--use-bodyparts", $RatKpmsBodyparts) }
    Invoke-Step -StepName "rat_kpms_apply" -Exe $OemPython -CmdArgs $applyArgs

    $ratSturmanCsv = Join-Path $ResultsDir "ehram_rat_sturman_bouts_$DateTag.csv"
    $ratResultsH5 = Join-Path $RatKpmsDir "pose\$ratModel\results_apply.h5"
    $stArgs = @(
        "-m", "maze.cli.sturman_bouts",
        "--manifest-csv", $RatCsv,
        "--results-h5", $ratResultsH5,
        "--out-csv", $ratSturmanCsv
    )
    Invoke-Step -StepName "rat_sturman_bouts" -Exe $OemPython -CmdArgs $stArgs
}

# --- 6) kpMS pose-only fit + apply (Mice — Sturman 13-keypoint SA-TVM preset matched 1:1 with rat) ---
if (-not $SkipSet.Contains("mouse_kpms") -and ($DryRun -or (Test-Path $MouseCsv))) {
    $mouseModel = "ehram_mouse_sa_tvm_$DateTag"
    $mouseBalance = if ($MouseManifest) { "sex,condition,cohort" } else { "cohort,session" }
    $fitArgs = @(
        "-m", "maze.kpms.fit",
        "--manifest-csv", $MouseCsv,
        "--project-dir", $MouseKpmsDir,
        "--model-name", $mouseModel,
        "--max-trials", "$KpmsMaxTrials",
        "--random-seed", "$RandomSeed",
        "--balance-by", $mouseBalance,
        "--no-enrich-labels",
        "--force-new"
    )
    if ($MouseKpmsBodyparts) { $fitArgs += @("--use-bodyparts", $MouseKpmsBodyparts) }
    if ($MouseKpmsLatentDim -gt 0) { $fitArgs += @("--latent-dim", "$MouseKpmsLatentDim") }
    if ($MouseKpmsConfThreshold -gt 0) { $fitArgs += @("--conf-threshold", "$MouseKpmsConfThreshold") }
    if ($KpmsStage1Iters -gt 0) { $fitArgs += @("--stage1-iters", "$KpmsStage1Iters") }
    if ($KpmsStage2Iters -gt 0) { $fitArgs += @("--stage2-iters", "$KpmsStage2Iters") }
    Invoke-Step -StepName "mouse_kpms_fit" -Exe $OemPython -CmdArgs $fitArgs

    $applyArgs = @(
        "-m", "maze.kpms.apply",
        "--manifest-csv", $MouseCsv,
        "--project-dir", $MouseKpmsDir,
        "--model-name", $mouseModel,
        "--num-iters", "$KpmsApplyIters",
        "--no-enrich-labels"
    )
    if ($MouseKpmsBodyparts) { $applyArgs += @("--use-bodyparts", $MouseKpmsBodyparts) }
    Invoke-Step -StepName "mouse_kpms_apply" -Exe $OemPython -CmdArgs $applyArgs

    $mouseSturmanCsv = Join-Path $ResultsDir "ehram_mouse_sturman_bouts_$DateTag.csv"
    $mouseResultsH5 = Join-Path $MouseKpmsDir "pose\$mouseModel\results_apply.h5"
    $stArgs = @(
        "-m", "maze.cli.sturman_bouts",
        "--manifest-csv", $MouseCsv,
        "--results-h5", $mouseResultsH5,
        "--out-csv", $mouseSturmanCsv
    )
    Invoke-Step -StepName "mouse_sturman_bouts" -Exe $OemPython -CmdArgs $stArgs
}

Write-Host "`nALL REQUESTED STEPS COMPLETE. ResultsDir=$ResultsDir" -ForegroundColor Green
