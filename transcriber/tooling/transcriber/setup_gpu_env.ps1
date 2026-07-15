param(
    [string]$PythonExe = "python",
    [string]$TorchIndexUrl = "https://download.pytorch.org/whl/cu128",
    [string]$TorchVersion = "2.8.0+cu128"
)

$ErrorActionPreference = "Stop"

$RootDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$VenvDir = Join-Path $PSScriptRoot ".venv-gpu"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

function Invoke-Step {
    param(
        [string]$Label,
        [scriptblock]$Script
    )
    Write-Host $Label
    & $Script
    if ($LASTEXITCODE -ne 0) {
        throw "Step failed: $Label (exit code $LASTEXITCODE)"
    }
}

Write-Host "RootDir=$RootDir"
Write-Host "VenvDir=$VenvDir"
Write-Host "TorchIndexUrl=$TorchIndexUrl"
Write-Host "TorchVersion=$TorchVersion"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Host "Creating .venv-gpu using $PythonExe"
    & $PythonExe -m venv $VenvDir
}

if (-not (Test-Path -LiteralPath $VenvPython)) {
    throw "Failed to create venv at $VenvDir"
}

Invoke-Step "Upgrading pip" { & $VenvPython -m pip install --upgrade pip }

Invoke-Step "Installing CUDA-enabled PyTorch" {
    & $VenvPython -m pip install --index-url $TorchIndexUrl "torch==$TorchVersion" "torchaudio==$TorchVersion"
}

Invoke-Step "Installing transcriber runtime dependencies" {
    & $VenvPython -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
}

Invoke-Step "Running GPU preflight" {
    & $VenvPython (Join-Path $PSScriptRoot "gpu_preflight.py")
}

Write-Host ""
Write-Host "GPU environment is ready."
Write-Host "Recommended run command: .\run_transcribe.bat"
Write-Host "Optional manual activation: $VenvDir\Scripts\Activate.ps1"
