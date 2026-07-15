[CmdletBinding()]
param(
    [string]$UrlsFile,
    [string]$CookiesFile,
    [string]$CookiesFromBrowser,
    [string]$YtDlpPath,
    [string]$FfmpegPath,
    [string]$DownloadSection,
    [string]$WhisperModel = "medium",
    [string]$Language = "en",
    [switch]$NoCookies,
    [switch]$AllowAnySite,
    [switch]$AllowPlaylists,
    [switch]$AllowMediumFallback,
    [switch]$KeepIntermediates,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
if (-not $RootDir) {
    $RootDir = (Get-Location).Path
}

$DownloaderScript = Join-Path $RootDir "media-downloader\scripts\download-media.ps1"
$TranscriberScript = Join-Path $RootDir "transcriber\run_transcribe.ps1"
$TranscriberInbox = Join-Path $RootDir "transcriber\recordings\current"

if (-not $UrlsFile) {
    $UrlsFile = Join-Path $RootDir "media-downloader\urls.txt"
}

foreach ($required in @($DownloaderScript, $TranscriberScript)) {
    if (-not (Test-Path -LiteralPath $required)) {
        throw "Required script not found: $required"
    }
}

$downloadParams = @{
    UrlsFile = $UrlsFile
    OutputDir = $TranscriberInbox
    AudioOnly = $true
}

if ($CookiesFile) {
    $downloadParams.CookiesFile = $CookiesFile
}
if ($CookiesFromBrowser) {
    $downloadParams.CookiesFromBrowser = $CookiesFromBrowser
}
if ($YtDlpPath) {
    $downloadParams.YtDlpPath = $YtDlpPath
}
if ($FfmpegPath) {
    $downloadParams.FfmpegPath = $FfmpegPath
}
if ($DownloadSection) {
    $downloadParams.DownloadSection = $DownloadSection
}
if ($NoCookies) {
    $downloadParams.NoCookies = $true
}
if ($AllowAnySite) {
    $downloadParams.AllowAnySite = $true
}
if ($AllowPlaylists) {
    $downloadParams.AllowPlaylists = $true
}
if ($DryRun) {
    $downloadParams.DryRun = $true
}

Write-Host "Step 1 of 2: download audio"
& $DownloaderScript @downloadParams

if ($DryRun) {
    Write-Host "Dry run complete. Transcription was not started."
    return
}

$transcribeArgs = @(
    "--whisper-model", $WhisperModel,
    "--language", $Language
)
if ($AllowMediumFallback) {
    $transcribeArgs += "--allow-medium-fallback"
}
if ($KeepIntermediates) {
    $transcribeArgs += "--keep-intermediates"
}

Write-Host ""
Write-Host "Step 2 of 2: transcribe downloaded audio"
& $TranscriberScript @transcribeArgs
exit $LASTEXITCODE
