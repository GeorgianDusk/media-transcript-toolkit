# Media Transcript Toolkit

A Windows toolkit for downloading X Spaces, X videos, and YouTube videos, then transcribing them locally with OpenAI Whisper.

It combines two independent tools:

| Tool | What it does |
| --- | --- |
| [Media downloader](media-downloader/README.md) | Wraps `yt-dlp` with an X/YouTube allowlist, safe defaults, cookie handling, audio extraction, and clear errors. |
| [Local transcriber](transcriber/README.md) | Runs Whisper on an NVIDIA CUDA GPU with progress tracking, quality checks, recovery stages, Markdown output, and optional correction learning. |

The downloader and transcriber can be used separately or as one workflow.

## What you need

- Windows 10 or 11
- PowerShell 5.1 or PowerShell 7
- Python
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)
- [ffmpeg](https://ffmpeg.org/)
- an NVIDIA GPU with a current driver and CUDA support for transcription

Downloading does not require a GPU. The included transcriber is intentionally GPU-only.

## Install

Clone the repository:

```powershell
git clone https://github.com/GeorgianDusk/media-transcript-toolkit.git
cd media-transcript-toolkit
```

Install `yt-dlp`, `ffmpeg`, and Python with your preferred Windows package manager or their official installers. Confirm that each command is available:

```powershell
yt-dlp --version
ffmpeg -version
python --version
nvidia-smi
```

You may instead place `yt-dlp.exe` and `ffmpeg.exe` inside `media-downloader/`. They are ignored by Git.

## Fastest workflow: download and transcribe

1. Create your private URL list:

   ```powershell
   Copy-Item .\media-downloader\urls.example.txt .\media-downloader\urls.txt
   ```

2. Add one recorded X Space, X video, or YouTube video URL per line.

3. Run:

   ```powershell
   .\download-and-transcribe.ps1
   ```

The script downloads audio into `transcriber/recordings/current/`, bootstraps the local CUDA transcription environment on the first run, writes Markdown files to `transcriber/transcripts/`, and moves successfully processed source audio to `transcriber/recordings/archive/`.

The first transcription run can take a while because it installs CUDA-enabled PyTorch and downloads the Whisper model.

### Useful combined options

Use browser cookies for media your logged-in account is allowed to view:

```powershell
.\download-and-transcribe.ps1 -CookiesFromBrowser chrome
```

Transcribe only the first ten minutes:

```powershell
.\download-and-transcribe.ps1 -DownloadSection "*00:00:00-00:10:00"
```

Use language auto-detection and a different Whisper model:

```powershell
.\download-and-transcribe.ps1 -Language auto -WhisperModel large-v3
```

Preview the download command without downloading or transcribing:

```powershell
.\download-and-transcribe.ps1 -DryRun
```

## Use each tool separately

Download media into `media-downloader/downloads/`:

```powershell
cd .\media-downloader
Copy-Item .\urls.example.txt .\urls.txt
.\scripts\download-media.ps1
```

Extract audio directly into the transcription inbox:

```powershell
.\scripts\download-media.ps1 -AudioOnly -OutputDir ..\transcriber\recordings\current
```

Then transcribe:

```powershell
cd ..\transcriber
.\run_transcribe.ps1
```

See the two tool READMEs for every option and the review-learning workflow.

## Privacy and safety

The repository ignores:

- `cookies.txt` and URL lists
- downloaded and archived media
- transcripts and reviewed transcript pairs
- model weights and virtual environments
- temporary audio, logs, run reports, and correction memory

Do not remove those ignore rules unless you have reviewed every affected file. Browser cookies are account credentials: never commit, paste, screenshot, or share them.

The transcription pipeline runs locally. Transcripts may still contain private, personal, confidential, or inaccurate information, so review them before sharing.

## Legal note

Use the downloader only for media you own or have permission to save, and follow the relevant website terms and applicable law. The toolkit does not bypass DRM or access controls. Cookies only let `yt-dlp` use a session that already has legitimate access.

## Tests

Run the offline downloader suite:

```powershell
.\media-downloader\tests\test-media-downloader.ps1
```

Run transcriber static and core tests without installing the GPU stack:

```powershell
.\transcriber\tests\test-transcriber-static.ps1
```

GitHub Actions runs both suites on Windows. A real end-to-end transcription test must be run locally on a CUDA-capable machine.

## License

MIT. See [LICENSE](LICENSE).
