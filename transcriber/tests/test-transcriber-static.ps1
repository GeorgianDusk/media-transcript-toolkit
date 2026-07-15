param(
    [string]$PythonExe,
    [ValidateSet("cuda", "cpu")]
    [string]$IncludeRuntimePreflight,
    [switch]$IncludeGpuPreflight
)

$ErrorActionPreference = "Stop"
$TestDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$ToolRoot = Split-Path -Parent $TestDir
$TranscriberDir = Join-Path $ToolRoot "tooling\transcriber"

if (-not $PythonExe) {
    $Command = Get-Command python -ErrorAction SilentlyContinue
    if (-not $Command) { $Command = Get-Command python3 -ErrorAction Stop }
    $PythonExe = $Command.Source
}
Write-Host "Using Python: $PythonExe"

$Scripts = @(
    "console_utils.py",
    "runtime_preflight.py",
    "runtime_utils.py",
    "gpu_preflight.py",
    "gpu_utils.py",
    "learn_from_reviews.py",
    "transcribe.py"
)
foreach ($script in $Scripts) {
    & $PythonExe -B -c "import pathlib, sys; path = pathlib.Path(sys.argv[1]); compile(path.read_text(encoding='utf-8'), str(path), 'exec')" (Join-Path $TranscriberDir $script)
    if ($LASTEXITCODE -ne 0) { throw "syntax compile failed for $script" }
}

& $PythonExe -B (Join-Path $TestDir "test_transcriber_core.py")
if ($LASTEXITCODE -ne 0) { throw "Core transcriber tests failed." }
& $PythonExe -B (Join-Path $TranscriberDir "learn_from_reviews.py") --help | Out-Null
if ($LASTEXITCODE -ne 0) { throw "learn_from_reviews.py --help failed." }

if ($IncludeGpuPreflight) { $IncludeRuntimePreflight = "cuda" }
if ($IncludeRuntimePreflight) {
    & $PythonExe -B (Join-Path $TranscriberDir "runtime_preflight.py") --device $IncludeRuntimePreflight --json | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "$IncludeRuntimePreflight runtime preflight failed." }
}

Write-Host "Transcriber static/core tests passed."
