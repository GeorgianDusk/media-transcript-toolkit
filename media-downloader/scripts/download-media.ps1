[CmdletBinding()]
param(
    [string]$UrlsFile,
    [string]$OutputDir,
    [string]$CookiesFile,
    [string]$YtDlpPath,
    [string]$FfmpegPath,
    [string]$CookiesFromBrowser,
    [string]$OutputTemplate = "%(extractor)s_%(uploader)s_%(id)s.%(ext)s",
    [ValidateRange(1, 64)]
    [int]$ConcurrentFragments = 16,
    [string]$DownloadSection,
    [switch]$AudioOnly,
    [switch]$AllowAnySite,
    [switch]$AllowPlaylists,
    [switch]$NoCookies,
    [switch]$DryRun,
    [string[]]$ExtraYtDlpArgs = @()
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$PythonScript = Join-Path $ScriptDir "download_media.py"

if (-not (Test-Path -LiteralPath $PythonScript)) {
    throw "Downloader core not found: $PythonScript"
}

$PythonCommand = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCommand) {
    $PythonCommand = Get-Command python3 -ErrorAction SilentlyContinue
}
if (-not $PythonCommand) {
    throw "Python 3 was not found. Install Python and ensure python or python3 is on PATH."
}

$argsList = @()
if ($UrlsFile) { $argsList += @("--urls-file", $UrlsFile) }
if ($OutputDir) { $argsList += @("--output-dir", $OutputDir) }
if ($CookiesFile) { $argsList += @("--cookies-file", $CookiesFile) }
if ($YtDlpPath) { $argsList += @("--yt-dlp-path", $YtDlpPath) }
if ($FfmpegPath) { $argsList += @("--ffmpeg-path", $FfmpegPath) }
if ($CookiesFromBrowser) { $argsList += @("--cookies-from-browser", $CookiesFromBrowser) }
if ($OutputTemplate) { $argsList += @("--output-template", $OutputTemplate) }
$argsList += @("--concurrent-fragments", [string]$ConcurrentFragments)
if ($DownloadSection) { $argsList += @("--download-section", $DownloadSection) }
if ($AudioOnly) { $argsList += "--audio-only" }
if ($AllowAnySite) { $argsList += "--allow-any-site" }
if ($AllowPlaylists) { $argsList += "--allow-playlists" }
if ($NoCookies) { $argsList += "--no-cookies" }
if ($DryRun) { $argsList += "--dry-run" }
foreach ($extraArg in $ExtraYtDlpArgs) {
    $argsList += "--extra-yt-dlp-arg=$extraArg"
}

$previousErrorActionPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $output = @(& $PythonCommand.Source $PythonScript @argsList 2>&1)
    $exitCode = $LASTEXITCODE
}
finally {
    $ErrorActionPreference = $previousErrorActionPreference
}
$output | ForEach-Object { Write-Host ([string]$_) }
if ($exitCode -ne 0) {
    $message = ($output | ForEach-Object { [string]$_ }) -join "`n"
    throw $message
}
exit 0
