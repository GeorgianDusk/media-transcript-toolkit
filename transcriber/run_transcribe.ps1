param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$TranscribeArgs
)

$ErrorActionPreference = "Stop"

$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
if (-not $ScriptRoot) {
    $ScriptRoot = (Get-Location).Path
}

$TranscriberDir = Join-Path $ScriptRoot "tooling\transcriber"
$SetupScript = Join-Path $TranscriberDir "setup_gpu_env.ps1"
$VenvPython = Join-Path $TranscriberDir ".venv-gpu\Scripts\python.exe"
$PreflightScript = Join-Path $TranscriberDir "gpu_preflight.py"
$TranscribeScript = Join-Path $TranscriberDir "transcribe.py"

function Assert-PathExists {
    param(
        [string]$PathValue,
        [string]$Label
    )
    if (-not (Test-Path $PathValue)) {
        throw "$Label not found: $PathValue"
    }
}

function Invoke-Bootstrap {
    Write-Host "Bootstrapping transcriber environment..."
    & powershell -NoProfile -ExecutionPolicy Bypass -File $SetupScript
    if ($LASTEXITCODE -ne 0) {
        throw "Setup script failed with exit code $LASTEXITCODE"
    }
}

function Test-VenvHealth {
    if (-not (Test-Path $VenvPython)) {
        return $false
    }

    & $VenvPython -c "import torch, whisper, soundfile, imageio_ffmpeg" *> $null
    return ($LASTEXITCODE -eq 0)
}

Assert-PathExists -PathValue $SetupScript -Label "Setup script"
Assert-PathExists -PathValue $PreflightScript -Label "GPU preflight script"
Assert-PathExists -PathValue $TranscribeScript -Label "Transcribe script"

if (-not (Test-VenvHealth)) {
    Invoke-Bootstrap
    if (-not (Test-VenvHealth)) {
        throw "Virtual environment health check failed after bootstrap. Run setup script manually and inspect errors."
    }
}

Write-Host "Running GPU preflight..."
& $VenvPython $PreflightScript
if ($LASTEXITCODE -ne 0) {
    throw "GPU preflight failed. Resolve CUDA issues before transcription."
}

Write-Host "Starting transcription..."
if ($TranscribeArgs -and $TranscribeArgs.Count -gt 0) {
    & $VenvPython $TranscribeScript @TranscribeArgs
}
else {
    & $VenvPython $TranscribeScript
}

$exitCode = $LASTEXITCODE
exit $exitCode
