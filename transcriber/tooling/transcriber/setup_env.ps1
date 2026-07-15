param(
    [ValidateSet("cuda", "cpu")]
    [string]$Device,
    [string]$PythonExe = "python",
    [string]$TorchVersion = "2.8.0",
    [string]$CudaIndexUrl = "https://download.pytorch.org/whl/cu128",
    [string]$CpuIndexUrl = "https://download.pytorch.org/whl/cpu"
)

$ErrorActionPreference = "Stop"
if (-not $Device) { throw "-Device must be cuda or cpu." }

$VenvDir = Join-Path $PSScriptRoot ".venv-windows-$Device"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$TorchIndexUrl = if ($Device -eq "cuda") { $CudaIndexUrl } else { $CpuIndexUrl }

function Invoke-Step {
    param([string]$Label, [scriptblock]$Script)
    Write-Host $Label
    & $Script
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $Label (exit code $LASTEXITCODE)" }
}

Write-Host "Device=$Device"
Write-Host "VenvDir=$VenvDir"
Write-Host "TorchIndexUrl=$TorchIndexUrl"

if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Host "Creating environment with $PythonExe"
    & $PythonExe -m venv $VenvDir
}
if (-not (Test-Path -LiteralPath $VenvPython)) { throw "Failed to create venv at $VenvDir" }

Invoke-Step "Upgrading pip" { & $VenvPython -m pip install --upgrade pip }
Invoke-Step "Installing $Device PyTorch" {
    & $VenvPython -m pip install --index-url $TorchIndexUrl "torch==$TorchVersion"
}
Invoke-Step "Installing transcriber dependencies" {
    & $VenvPython -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
}
Invoke-Step "Running runtime preflight" {
    & $VenvPython (Join-Path $PSScriptRoot "runtime_preflight.py") --device $Device
}

Write-Host "Environment is ready: $VenvDir"
