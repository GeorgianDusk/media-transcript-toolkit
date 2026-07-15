param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$LearnArgs
)

$ErrorActionPreference = "Stop"
$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
$LearnScript = Join-Path $ScriptRoot "tooling\transcriber\learn_from_reviews.py"
$PythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCommand) { $PythonCommand = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $PythonCommand) { throw "Python 3 was not found." }
if (-not (Test-Path -LiteralPath $LearnScript)) { throw "Learn script not found: $LearnScript" }

Write-Host "Learning from reviewed transcripts..."
& $PythonCommand.Source $LearnScript @LearnArgs
exit $LASTEXITCODE
