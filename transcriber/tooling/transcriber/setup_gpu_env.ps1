param(
    [string]$PythonExe = "python",
    [string]$TorchIndexUrl = "https://download.pytorch.org/whl/cu128",
    [string]$TorchVersion = "2.8.0"
)

$ErrorActionPreference = "Stop"
$SetupScript = Join-Path $PSScriptRoot "setup_env.ps1"
Write-Warning "setup_gpu_env.ps1 is retained for compatibility. setup_env.ps1 -Device cuda is the canonical setup command."
& $SetupScript -Device cuda -PythonExe $PythonExe -CudaIndexUrl $TorchIndexUrl -TorchVersion $TorchVersion
exit $LASTEXITCODE
