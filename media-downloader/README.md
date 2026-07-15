# Media Downloader

Download public or permissioned X/Twitter and YouTube media through a cross-platform Python wrapper around [yt-dlp](https://github.com/yt-dlp/yt-dlp).

The default allowlist accepts X/Twitter and YouTube URLs. Playlists are disabled unless explicitly enabled, existing files are not overwritten, and cookies are kept out of Git.

## Requirements

- Windows with PowerShell or Linux with Bash
- Python 3
- `yt-dlp`
- `ffmpeg` for recorded X Spaces, audio extraction, format merging, and section clipping

## Quick start

Windows:

```powershell
Copy-Item .\urls.example.txt .\urls.txt
.\scripts\download-media.ps1
```

Linux:

```bash
cp urls.example.txt urls.txt
./scripts/download-media.sh
```

Files land in `downloads/`.

## Common options

| Purpose | Windows | Linux |
| --- | --- | --- |
| Audio only | `-AudioOnly` | `--audio-only` |
| First two minutes | `-DownloadSection "*00:00:00-00:02:00"` | `--download-section "*00:00:00-00:02:00"` |
| Preview only | `-DryRun` | `--dry-run` |
| Allow a playlist | `-AllowPlaylists` | `--allow-playlists` |
| Try another supported yt-dlp site | `-AllowAnySite` | `--allow-any-site` |
| Browser cookies | `-CookiesFromBrowser chrome` | `--cookies-from-browser firefox` |
| Ignore cookies.txt | `-NoCookies` | `--no-cookies` |

Use `-UrlsFile`/`--urls-file`, `-OutputDir`/`--output-dir`, `-YtDlpPath`/`--yt-dlp-path`, and `-FfmpegPath`/`--ffmpeg-path` to override paths.

Accepted by default are `x.com`, `twitter.com`, `youtube.com`, `youtu.be`, and `youtube-nocookie.com`, including relevant subdomains. Actual support depends on the installed `yt-dlp` version and what each service exposes.

## Cookies and restricted media

Public media often works without cookies. For media your logged-in account is allowed to view, use browser-cookie extraction or place a Netscape-format `cookies.txt` in this folder. Never commit, share, paste, or screenshot cookie values. The tool validates the cookie-file shape and does not print cookie contents.

## Send downloads to the transcriber

Windows:

```powershell
.\scripts\download-media.ps1 -AudioOnly -OutputDir ..\transcriber\recordings\current
```

Linux:

```bash
./scripts/download-media.sh --audio-only --output-dir ../transcriber/recordings/current
```

## Tests

The cross-platform core tests make no network requests:

```text
python media-downloader/tests/test_media_downloader.py
```

Windows also has a PowerShell adapter regression suite: `media-downloader/tests/test-media-downloader.ps1`.

Only download media you own or are permitted to save. This project does not bypass account permissions, paywalls, DRM, deleted media, or service access controls.
