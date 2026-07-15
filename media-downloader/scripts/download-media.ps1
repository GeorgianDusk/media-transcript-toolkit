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
if (-not $ScriptDir) {
    $ScriptDir = (Get-Location).Path
}
$ToolRoot = Split-Path -Parent $ScriptDir

if (-not $UrlsFile) {
    $UrlsFile = Join-Path $ToolRoot "urls.txt"
}
if (-not $OutputDir) {
    $OutputDir = Join-Path $ToolRoot "downloads"
}
if (-not $CookiesFile) {
    $CookiesFile = Join-Path $ToolRoot "cookies.txt"
}

function Resolve-Executable {
    param(
        [string]$ExplicitPath,
        [string]$LocalFileName,
        [string]$CommandName,
        [switch]$Required
    )

    if ($ExplicitPath) {
        if (-not (Test-Path -LiteralPath $ExplicitPath)) {
            throw "Executable path not found: $ExplicitPath"
        }
        return (Resolve-Path -LiteralPath $ExplicitPath).Path
    }

    $localPath = Join-Path $ToolRoot $LocalFileName
    if (Test-Path -LiteralPath $localPath) {
        return (Resolve-Path -LiteralPath $localPath).Path
    }

    $command = Get-Command $CommandName -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    if ($Required) {
        throw "$CommandName was not found. Install it or place $LocalFileName in the media-downloader folder."
    }

    return $null
}

function Test-SupportedUrl {
    param([string]$Url)

    try {
        $uri = [Uri]$Url
    }
    catch {
        return $false
    }

    if ($uri.Scheme -notin @("http", "https")) {
        return $false
    }

    $urlHost = $uri.Host.ToLowerInvariant()
    return (
        $urlHost -eq "x.com" -or
        $urlHost -eq "twitter.com" -or
        $urlHost -eq "mobile.twitter.com" -or
        $urlHost.EndsWith(".twitter.com") -or
        $urlHost -eq "youtube.com" -or
        $urlHost.EndsWith(".youtube.com") -or
        $urlHost -eq "youtu.be" -or
        $urlHost -eq "youtube-nocookie.com" -or
        $urlHost.EndsWith(".youtube-nocookie.com")
    )
}

function Quote-Arg {
    param([string]$Value)

    if ($Value -match '[\s"]') {
        return '"' + ($Value -replace '"', '\"') + '"'
    }
    return $Value
}

function Format-CommandPreview {
    param(
        [string]$Executable,
        [string[]]$Arguments
    )

    $items = @($Executable) + @($Arguments)
    return ($items | ForEach-Object { Quote-Arg ([string]$_) }) -join " "
}

function Test-NetscapeCookiesFile {
    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return $false
    }

    $lines = @(Get-Content -LiteralPath $Path -TotalCount 50 -ErrorAction Stop)
    if ($lines.Count -eq 0) {
        return $false
    }

    foreach ($line in $lines) {
        $trimmed = $line.Trim()
        if (-not $trimmed) {
            continue
        }
        if ($trimmed.StartsWith("# Netscape HTTP Cookie File")) {
            return $true
        }
        if ($trimmed.StartsWith("#HttpOnly_")) {
            $trimmed = $trimmed.Substring("#HttpOnly_".Length)
        }
        if ($trimmed.StartsWith("#")) {
            continue
        }
        $fields = $trimmed -split "`t"
        if ($fields.Count -ge 7) {
            return $true
        }
    }

    return $false
}

function Get-OutputText {
    param([object[]]$Output)

    return (($Output | ForEach-Object { [string]$_ }) -join "`n")
}

function Get-OutputTail {
    param(
        [object[]]$Output,
        [int]$Lines = 12
    )

    $strings = @($Output | ForEach-Object { [string]$_ })
    if ($strings.Count -le $Lines) {
        return ($strings -join "`n")
    }
    return (($strings | Select-Object -Last $Lines) -join "`n")
}

function Get-FriendlyYtDlpError {
    param(
        [object[]]$Output,
        [string]$AuthMode,
        [string]$CookiesFilePath,
        [string]$BrowserCookieSource
    )

    $text = Get-OutputText -Output $Output

    if ($text -match "(?i)does not look like a Netscape format cookies file|invalid length .*cookie file") {
        return "The cookies file is invalid. Export a fresh Netscape-format cookies.txt, replace $CookiesFilePath, or use -NoCookies for public media."
    }

    if ($text -match "(?i)Could not copy .*cookie database|database is locked") {
        return "Browser cookies could not be read from $BrowserCookieSource. Close the browser and try again, use a different browser source, or export a fresh cookies.txt."
    }

    if ($text -match "(?i)Bad guest token|guest token") {
        return "X's no-login guest-token flow failed. Update yt-dlp, retry later, or use -CookiesFromBrowser/a fresh cookies.txt for a logged-in session."
    }

    if ($text -match "(?i)Failed to decrypt with DPAPI|failed to decrypt|could not decrypt") {
        return "Browser cookies were found but could not be decrypted. Use the same Windows user/session, try another browser source, or export a fresh cookies.txt."
    }

    if ($text -match "(?i)login required|sign in to confirm|not authorized|unauthorized|HTTP Error 401|HTTP Error 403|forbidden|private|protected|age-restricted|authentication|Could not authenticate") {
        if ($AuthMode -eq "file") {
            return "The service rejected the current cookies file. Export fresh cookies while logged into an account that can view the media, then retry."
        }
        if ($AuthMode -eq "browser") {
            return "The service rejected the browser session. Confirm that the browser is logged into an account that can view the media, then retry."
        }
        return "This media requires authentication. Use -CookiesFromBrowser or a fresh Netscape-format cookies.txt from an account that can view it."
    }

    if ($text -match "(?i)No video formats found|no formats found|No video could be found|There is no video|not a recorded Space|Space.*not.*record|Video unavailable") {
        return "No downloadable media was found. The item may be unavailable, the X Space may not have been recorded, or the service may not expose a downloadable format."
    }

    if ($text -match "(?i)Unsupported URL|No suitable extractor") {
        return "yt-dlp does not support this URL. This tool accepts X/Twitter and YouTube URLs by default; -AllowAnySite only removes the local host check."
    }

    if ($text -match "(?i)ffmpeg.*not found|ffmpeg.*required|m3u8|merge") {
        return "Download failed during media processing. Install ffmpeg, pass -FfmpegPath, or update ffmpeg and retry."
    }

    if ($text -match "(?i)timed out|Temporary failure|NameResolutionFailure|Could not resolve|network|TLS|SSL") {
        return "Network failure while contacting the media service. Retry later or check network/VPN/firewall settings."
    }

    return "yt-dlp failed. Update yt-dlp first; if the URL is restricted, retry with -CookiesFromBrowser or a fresh cookies.txt."
}

if (-not (Test-Path -LiteralPath $UrlsFile)) {
    throw "URL file not found: $UrlsFile. Copy urls.example.txt to urls.txt and add one X or YouTube URL per line."
}

$resolvedUrlsFile = (Resolve-Path -LiteralPath $UrlsFile).Path
$urls = @(Get-Content -LiteralPath $resolvedUrlsFile |
    ForEach-Object { $_.Trim() } |
    Where-Object { $_ -and -not $_.StartsWith("#") })

if ($urls.Count -eq 0) {
    throw "No URLs found in $resolvedUrlsFile."
}

if (-not $AllowAnySite) {
    $unsupportedUrls = @($urls | Where-Object { -not (Test-SupportedUrl $_) })
    if ($unsupportedUrls.Count -gt 0) {
        throw "Unsupported host rejected: $($unsupportedUrls[0]). X/Twitter and YouTube are enabled by default; use -AllowAnySite to let yt-dlp try another site."
    }
}

if ($NoCookies -and $CookiesFromBrowser) {
    throw "Choose either -NoCookies or -CookiesFromBrowser, not both."
}

$ytDlp = Resolve-Executable -ExplicitPath $YtDlpPath -LocalFileName "yt-dlp.exe" -CommandName "yt-dlp" -Required
$ffmpeg = Resolve-Executable -ExplicitPath $FfmpegPath -LocalFileName "ffmpeg.exe" -CommandName "ffmpeg"

$hasSpaceUrl = @($urls | Where-Object { $_ -match "/i/spaces/" }).Count -gt 0
$needsFfmpeg = $hasSpaceUrl -or $AudioOnly -or [bool]$DownloadSection
if ($needsFfmpeg -and -not $ffmpeg) {
    if ($DownloadSection -or $AudioOnly) {
        throw "ffmpeg is required for -DownloadSection and -AudioOnly. Install ffmpeg or pass -FfmpegPath."
    }
    Write-Warning "Recorded X Spaces usually require ffmpeg for HLS merging. Install ffmpeg if the download fails."
}

if (-not (Test-Path -LiteralPath $OutputDir)) {
    New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
}
$resolvedOutputDir = (Resolve-Path -LiteralPath $OutputDir).Path

$ytArgs = @(
    "--batch-file", $resolvedUrlsFile,
    "--paths", $resolvedOutputDir,
    "--output", $OutputTemplate,
    "--no-overwrites",
    "--ignore-errors",
    "--no-mtime",
    "--concurrent-fragments", [string]$ConcurrentFragments
)

if (-not $AllowPlaylists) {
    $ytArgs += "--no-playlist"
}

$authMode = "none"
if ($CookiesFromBrowser) {
    $ytArgs += @("--cookies-from-browser", $CookiesFromBrowser)
    $authMode = "browser"
    Write-Host "Using browser cookies from $CookiesFromBrowser. Cookie contents will not be printed."
}
elseif (-not $NoCookies -and (Test-Path -LiteralPath $CookiesFile)) {
    if (-not (Test-NetscapeCookiesFile -Path $CookiesFile)) {
        throw "Cookies file exists but does not look like Netscape cookies.txt: $CookiesFile. Export a fresh cookies.txt or use -NoCookies for public media."
    }
    $ytArgs += @("--cookies", (Resolve-Path -LiteralPath $CookiesFile).Path)
    $authMode = "file"
    Write-Host "Using cookies file for auth. Cookie contents were not read or printed."
}
else {
    Write-Host "No cookies file in use."
}

if ($ffmpeg) {
    $ytArgs += @("--ffmpeg-location", $ffmpeg)
}

if ($AudioOnly) {
    $ytArgs += @("--extract-audio", "--audio-format", "m4a")
}

if ($DownloadSection) {
    $ytArgs += @("--download-sections", $DownloadSection)
}

if ($ExtraYtDlpArgs) {
    $ytArgs += $ExtraYtDlpArgs
}

Write-Host "Media URLs: $($urls.Count)"
Write-Host "Output folder: $resolvedOutputDir"

$preview = Format-CommandPreview -Executable $ytDlp -Arguments $ytArgs
if ($DryRun) {
    Write-Host "Dry run only. Command:"
    Write-Host $preview
    return
}

Write-Host "Starting download..."
$previousErrorActionPreference = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $ytDlpOutput = @(& $ytDlp @ytArgs 2>&1)
    $exitCode = $LASTEXITCODE
}
finally {
    $ErrorActionPreference = $previousErrorActionPreference
}
$ytDlpOutput | ForEach-Object { Write-Host ([string]$_) }

if ($exitCode -ne 0) {
    $friendly = Get-FriendlyYtDlpError -Output $ytDlpOutput -AuthMode $authMode -CookiesFilePath $CookiesFile -BrowserCookieSource $CookiesFromBrowser
    $tail = Get-OutputTail -Output $ytDlpOutput
    throw "$friendly`n`nLast yt-dlp output:`n$tail"
}

Write-Host "Done."
return
