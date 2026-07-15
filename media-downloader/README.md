# Media Downloader

Download public or permissioned media from X/Twitter and YouTube with a safer Windows wrapper around [yt-dlp](https://github.com/yt-dlp/yt-dlp).

The default host allowlist accepts X/Twitter and YouTube URLs. Playlists are disabled unless you explicitly enable them, downloads never overwrite existing files, and cookies are kept out of Git.

Only download media you own or are permitted to save. This project does not bypass account permissions, paywalls, DRM, deleted media, or service access controls.

## Requirements

- Windows PowerShell 5.1 or PowerShell 7
- `yt-dlp`
- `ffmpeg` for recorded X Spaces, audio extraction, format merging, and time-section clipping

Install both tools with your preferred Windows package manager, or download them from their official projects. You can also place `yt-dlp.exe` and `ffmpeg.exe` directly in this folder; both filenames are ignored by Git.

## Quick start

1. Copy the example URL list:

   ```powershell
   Copy-Item .\urls.example.txt .\urls.txt
   ```

2. Add one X Space, X video, or YouTube URL per line to `urls.txt`.

3. Download the media:

   ```powershell
   .\scripts\download-media.ps1
   ```

Files land in `downloads/`.

## Supported URLs

Accepted by default:

- `x.com` and `twitter.com` status/video URLs
- recorded X Spaces
- `youtube.com`, `youtu.be`, and `youtube-nocookie.com` video URLs

Support still depends on the installed `yt-dlp` version and what each service exposes. Update `yt-dlp` if a previously working public URL stops extracting.

A URL from another service is rejected before download. If you understand the implications and `yt-dlp` supports the site, opt in with:

```powershell
.\scripts\download-media.ps1 -AllowAnySite
```

This switch only removes the local host guard; it does not add a new `yt-dlp` extractor or bypass access controls.

## Useful commands

Extract audio as M4A, which is ideal for transcription:

```powershell
.\scripts\download-media.ps1 -AudioOnly
```

Download only the first two minutes:

```powershell
.\scripts\download-media.ps1 -DownloadSection "*00:00:00-00:02:00"
```

Preview the exact command without downloading:

```powershell
.\scripts\download-media.ps1 -DryRun
```

Choose a different URL file or output folder:

```powershell
.\scripts\download-media.ps1 -UrlsFile .\my-urls.txt -OutputDir C:\Media
```

Allow a YouTube playlist instead of downloading only the linked video:

```powershell
.\scripts\download-media.ps1 -AllowPlaylists
```

Pass advanced arguments directly to `yt-dlp`:

```powershell
.\scripts\download-media.ps1 -ExtraYtDlpArgs "--verbose"
```

## Cookies and restricted media

Public media often works without cookies. For a URL that your logged-in account is allowed to view, you can ask `yt-dlp` to read browser cookies:

```powershell
.\scripts\download-media.ps1 -CookiesFromBrowser chrome
```

Common browser sources include `chrome`, `edge`, `firefox`, and `brave`, subject to `yt-dlp` support.

Alternatively, place a Netscape-format `cookies.txt` in this folder. The script detects it automatically. Force a public, cookie-free attempt with:

```powershell
.\scripts\download-media.ps1 -NoCookies
```

Security rules:

- never commit or share `cookies.txt`
- never paste cookie values into issues, chats, screenshots, or logs
- use cookies only from an account that can legitimately view the media
- close the browser if its cookie database is locked

The script validates the cookie-file shape and does not print cookie contents.

## Send downloads to the transcriber

From this folder:

```powershell
.\scripts\download-media.ps1 -AudioOnly -OutputDir ..\transcriber\recordings\current
cd ..\transcriber
.\run_transcribe.ps1
```

The repository root also includes `download-and-transcribe.ps1` to run those two stages together.

## Tests

The test suite uses fake local executables and makes no network requests:

```powershell
.\tests\test-media-downloader.ps1
```

Generated media, partial downloads, URLs, cookies, and locally placed executables are ignored by Git.
