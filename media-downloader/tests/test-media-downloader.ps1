$ErrorActionPreference = "Stop"

$TestDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$ToolRoot = Split-Path -Parent $TestDir
$ScriptPath = Join-Path $ToolRoot "scripts\download-media.ps1"
$RunRoot = Join-Path $env:TEMP ("media-downloader-tests-" + [Guid]::NewGuid().ToString("N"))

function New-TestCase {
    param([string]$Name)

    $root = Join-Path $RunRoot $Name
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    return $root
}

function Invoke-ExpectFailure {
    param(
        [scriptblock]$Script,
        [string]$Contains
    )

    try {
        & $Script
    }
    catch {
        if ($_.Exception.Message -notlike "*$Contains*") {
            throw "Expected failure containing '$Contains' but got: $($_.Exception.Message)"
        }
        return
    }

    throw "Expected command to fail with '$Contains'."
}

function Write-Urls {
    param(
        [string]$Path,
        [string[]]$Lines
    )

    Set-Content -LiteralPath $Path -Value $Lines -Encoding UTF8
}

function New-FakeYtDlp {
    param(
        [string]$CaseDir,
        [string[]]$Body = @()
    )

    $fakeYtDlp = Join-Path $CaseDir "yt-dlp.cmd"
    $lines = @("@echo off")
    $lines += $Body
    if (-not ($Body | Where-Object { $_ -match "^exit /b " })) {
        $lines += "exit /b 0"
    }
    Set-Content -LiteralPath $fakeYtDlp -Value $lines -Encoding ASCII
    return $fakeYtDlp
}

Write-Host "Running media downloader tests..."
New-Item -ItemType Directory -Force -Path $RunRoot | Out-Null

try {
    $case = New-TestCase "supported-dry-run"
    $urls = Join-Path $case "urls.txt"
    $out = Join-Path $case "downloads"
    $fakeFfmpeg = Join-Path $case "ffmpeg.exe"
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case
    New-Item -ItemType File -Force -Path $fakeFfmpeg | Out-Null
    Write-Urls -Path $urls -Lines @(
        "# comments are ignored",
        "https://x.com/i/spaces/1DxLdveqkEQxm?s=20",
        "",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )
    $dryRunOutput = (& $ScriptPath -UrlsFile $urls -OutputDir $out -YtDlpPath $fakeYtDlp -FfmpegPath $fakeFfmpeg -AudioOnly -DownloadSection "*00:00:00-00:02:00" -DryRun *>&1) -join "`n"
    foreach ($expected in @("--no-playlist", "--extract-audio", "--download-sections")) {
        if ($dryRunOutput -notlike "*$expected*") {
            throw "Dry run did not include $expected. Output: $dryRunOutput"
        }
    }
    if (-not (Test-Path -LiteralPath $out)) {
        throw "Dry run should create or verify the output directory."
    }

    $case = New-TestCase "short-youtube-url"
    $urls = Join-Path $case "urls.txt"
    Write-Urls -Path $urls -Lines @("https://youtu.be/dQw4w9WgXcQ")
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case
    & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath $fakeYtDlp -DryRun | Out-Null

    $case = New-TestCase "browser-auth"
    $urls = Join-Path $case "urls.txt"
    $out = Join-Path $case "downloads"
    $argFile = Join-Path $case "args.txt"
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case -Body @("echo %* > ""$argFile""")
    Write-Urls -Path $urls -Lines @("https://x.com/i/status/2014339263127847160")
    & $ScriptPath -UrlsFile $urls -OutputDir $out -YtDlpPath $fakeYtDlp -CookiesFromBrowser "chrome" | Out-Null
    $capturedBrowserArgs = Get-Content -LiteralPath $argFile -Raw
    if ($capturedBrowserArgs -notlike "*--cookies-from-browser*chrome*") {
        throw "Invocation should include --cookies-from-browser when -CookiesFromBrowser is used."
    }

    $case = New-TestCase "reject"
    $urls = Join-Path $case "urls.txt"
    Write-Urls -Path $urls -Lines @("https://example.com/video")
    Invoke-ExpectFailure -Contains "Unsupported host rejected" -Script {
        & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath (New-FakeYtDlp -CaseDir $case) -DryRun | Out-Null
    }

    $case = New-TestCase "allow-any-site"
    $urls = Join-Path $case "urls.txt"
    $argFile = Join-Path $case "args.txt"
    Write-Urls -Path $urls -Lines @("https://example.com/video")
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case -Body @("echo %* > ""$argFile""")
    & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath $fakeYtDlp -AllowAnySite | Out-Null
    if (-not (Test-Path -LiteralPath $argFile)) {
        throw "-AllowAnySite should let yt-dlp receive an otherwise unsupported host."
    }

    $case = New-TestCase "allow-playlists"
    $urls = Join-Path $case "urls.txt"
    $argFile = Join-Path $case "args.txt"
    Write-Urls -Path $urls -Lines @("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123")
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case -Body @("echo %* > ""$argFile""")
    & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath $fakeYtDlp -AllowPlaylists | Out-Null
    $playlistArgs = Get-Content -LiteralPath $argFile -Raw
    if ($playlistArgs -like "*--no-playlist*") {
        throw "-AllowPlaylists should remove the default --no-playlist guard."
    }

    $case = New-TestCase "empty"
    $urls = Join-Path $case "urls.txt"
    Write-Urls -Path $urls -Lines @("# nothing here", "")
    Invoke-ExpectFailure -Contains "No URLs found" -Script {
        & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath (New-FakeYtDlp -CaseDir $case) -DryRun | Out-Null
    }

    $case = New-TestCase "bad-cookies"
    $urls = Join-Path $case "urls.txt"
    $cookies = Join-Path $case "cookies.txt"
    Write-Urls -Path $urls -Lines @("https://x.com/i/status/2014339263127847160")
    Set-Content -LiteralPath $cookies -Value "not a netscape cookie file" -Encoding UTF8
    Invoke-ExpectFailure -Contains "does not look like Netscape cookies.txt" -Script {
        & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath (New-FakeYtDlp -CaseDir $case) -CookiesFile $cookies -DryRun | Out-Null
    }

    $case = New-TestCase "cookie-file"
    $urls = Join-Path $case "urls.txt"
    $out = Join-Path $case "downloads"
    $argFile = Join-Path $case "args.txt"
    $cookies = Join-Path $case "cookies.txt"
    Write-Urls -Path $urls -Lines @("https://x.com/i/status/2014339263127847160")
    Set-Content -LiteralPath $cookies -Value @(
        "# Netscape HTTP Cookie File",
        ".x.com`tTRUE`t/`tTRUE`t1893456000`tauth_token`tfake"
    ) -Encoding UTF8
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case -Body @("echo %* > ""$argFile""")
    & $ScriptPath -UrlsFile $urls -OutputDir $out -YtDlpPath $fakeYtDlp -CookiesFile $cookies | Out-Null
    $capturedArgs = Get-Content -LiteralPath $argFile -Raw
    foreach ($expected in @("--batch-file", "--paths", "--output", "--cookies", "--no-overwrites", "--ignore-errors", "--no-playlist")) {
        if ($capturedArgs -notlike "*$expected*") {
            throw "Fake yt-dlp args did not include $expected. Args: $capturedArgs"
        }
    }

    $case = New-TestCase "browser-fail"
    $urls = Join-Path $case "urls.txt"
    Write-Urls -Path $urls -Lines @("https://x.com/i/status/2014339263127847160")
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case -Body @(
        "echo Extracting cookies from chrome 1>&2",
        "echo ERROR: Could not copy Chrome cookie database 1>&2",
        "exit /b 1"
    )
    Invoke-ExpectFailure -Contains "Browser cookies could not be read from chrome" -Script {
        & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath $fakeYtDlp -CookiesFromBrowser "chrome" | Out-Null
    }

    $case = New-TestCase "auth-fail"
    $urls = Join-Path $case "urls.txt"
    Write-Urls -Path $urls -Lines @("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case -Body @(
        "echo ERROR: HTTP Error 401: Unauthorized 1>&2",
        "exit /b 1"
    )
    Invoke-ExpectFailure -Contains "media requires authentication" -Script {
        & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath $fakeYtDlp -NoCookies | Out-Null
    }

    $case = New-TestCase "guest-token"
    $urls = Join-Path $case "urls.txt"
    Write-Urls -Path $urls -Lines @("https://x.com/i/status/2014339263127847160")
    $fakeYtDlp = New-FakeYtDlp -CaseDir $case -Body @(
        "echo ERROR: Error(s) while querying API: Bad guest token 1>&2",
        "exit /b 1"
    )
    Invoke-ExpectFailure -Contains "no-login guest-token flow failed" -Script {
        & $ScriptPath -UrlsFile $urls -OutputDir (Join-Path $case "downloads") -YtDlpPath $fakeYtDlp -NoCookies | Out-Null
    }

    Write-Host "Media downloader tests passed."
}
finally {
    if ((Test-Path -LiteralPath $RunRoot) -and $RunRoot.StartsWith($env:TEMP, [StringComparison]::OrdinalIgnoreCase)) {
        Remove-Item -LiteralPath $RunRoot -Recurse -Force
    }
}
$global:LASTEXITCODE = 0
exit 0
