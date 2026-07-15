param(
    [ValidateSet("auto", "cuda", "cpu")]
    [string]$Device = "auto",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$TranscribeArgs
)

$ErrorActionPreference = "Stop"
$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
$RuntimeDir = Join-Path $ScriptRoot "tooling\transcriber"
$SetupScript = Join-Path $RuntimeDir "setup_env.ps1"
$PreflightScript = Join-Path $RuntimeDir "runtime_preflight.py"
$TranscribeScript = Join-Path $RuntimeDir "transcribe.py"
$script:VenvPython = $null

function Get-EnvironmentPython {
    param([string]$SelectedDevice)
    $canonical = Join-Path $RuntimeDir ".venv-windows-$SelectedDevice\Scripts\python.exe"
    if (Test-Path -LiteralPath $canonical) { return $canonical }
    $legacy = Join-Path $RuntimeDir ".venv-gpu\Scripts\python.exe"
    if ($SelectedDevice -eq "cuda" -and (Test-Path -LiteralPath $legacy)) { return $legacy }
    return $canonical
}

function Test-EnvironmentHealth {
    param([string]$PythonPath, [string]$SelectedDevice)
    if (-not (Test-Path -LiteralPath $PythonPath)) { return $false }
    & $PythonPath -c "import torch, whisper, soundfile, imageio_ffmpeg" *> $null
    if ($LASTEXITCODE -ne 0) { return $false }
    & $PythonPath $PreflightScript --device $SelectedDevice --json *> $null
    return ($LASTEXITCODE -eq 0)
}

function Initialize-Environment {
    param([string]$SelectedDevice)
    $candidate = Get-EnvironmentPython -SelectedDevice $SelectedDevice
    if (-not (Test-EnvironmentHealth -PythonPath $candidate -SelectedDevice $SelectedDevice)) {
        Write-Host "Bootstrapping $SelectedDevice transcriber environment..."
        & powershell -NoProfile -ExecutionPolicy Bypass -File $SetupScript -Device $SelectedDevice
        if ($LASTEXITCODE -ne 0) { throw "$SelectedDevice setup failed with exit code $LASTEXITCODE" }
        $candidate = Join-Path $RuntimeDir ".venv-windows-$SelectedDevice\Scripts\python.exe"
    }
    if (-not (Test-EnvironmentHealth -PythonPath $candidate -SelectedDevice $SelectedDevice)) {
        throw "$SelectedDevice virtual environment failed its runtime preflight."
    }
    $script:VenvPython = $candidate
}

foreach ($required in @($SetupScript, $PreflightScript, $TranscribeScript)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Required file not found: $required" }
}

if ($Device -eq "auto") {
    $NvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    $SelectedDevice = if ($NvidiaSmi) { "cuda" } else { "cpu" }
}
else {
    $SelectedDevice = $Device
}

try {
    Initialize-Environment -SelectedDevice $SelectedDevice
}
catch {
    if ($Device -eq "auto" -and $SelectedDevice -eq "cuda") {
        Write-Warning "CUDA initialization failed; automatically falling back to CPU. $($_.Exception.Message)"
        $SelectedDevice = "cpu"
        Initialize-Environment -SelectedDevice $SelectedDevice
    }
    else { throw }
}

Write-Host "Selected transcription device: $SelectedDevice"
& $script:VenvPython $PreflightScript --device $SelectedDevice
if ($LASTEXITCODE -ne 0) { throw "$SelectedDevice runtime preflight failed." }

$runtimeArgs = @("--device", $SelectedDevice)
if ($TranscribeArgs) { $runtimeArgs += $TranscribeArgs }
& $script:VenvPython $TranscribeScript @runtimeArgs
exit $LASTEXITCODE
