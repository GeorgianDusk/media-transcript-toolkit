# Media Transcript Toolkit

A Windows and Linux toolkit for downloading X Spaces, X videos, and YouTube videos, then transcribing them locally with OpenAI Whisper.

| Tool | What it does |
| --- | --- |
| [Media downloader](media-downloader/README.md) | Wraps `yt-dlp` with an X/YouTube allowlist, safe defaults, cookie handling, audio extraction, and clear errors. |
| [Local transcriber](transcriber/README.md) | Runs Whisper on an NVIDIA CUDA GPU when available or on CPU, with progress tracking, quality checks, recovery stages, Markdown output, and optional correction learning. |

The tools can be used separately or as one workflow. Downloads do not require a GPU.

## Requirements

- Windows 10/11 with PowerShell 5.1+ or a current Linux distribution with Bash
- Python 3
- [yt-dlp](https://github.com/yt-dlp/yt-dlp)
- [ffmpeg](https://ffmpeg.org/)
- optional: an NVIDIA GPU and current driver for much faster transcription

The launcher creates an isolated Python environment on first use. `--device auto` is the default: it uses CUDA when it passes preflight and otherwise falls back to CPU. Separate environments are used for Windows/Linux and CPU/CUDA.

## Install

```text
git clone https://github.com/GeorgianDusk/media-transcript-toolkit.git
cd media-transcript-toolkit
```

Install Python, `yt-dlp`, and `ffmpeg` using their official instructions or your OS package manager, then confirm they are available.

Windows:

```powershell
python --version
yt-dlp --version
ffmpeg -version
```

Linux:

```bash
python3 --version
yt-dlp --version
ffmpeg -version
```

On Ubuntu/Debian, also install `python3-venv` if it is not already present.

## Download and transcribe

Create a private URL list and add one recorded X Space, X video, or YouTube video URL per line.

Windows:

```powershell
Copy-Item .\media-downloader\urls.example.txt .\media-downloader\urls.txt
.\download-and-transcribe.ps1
```

Linux:

```bash
cp media-downloader/urls.example.txt media-downloader/urls.txt
./download-and-transcribe.sh
```

The workflow downloads audio into `transcriber/recordings/current/`, writes Markdown transcripts to `transcriber/transcripts/`, and archives successfully processed source audio in `transcriber/recordings/archive/`.

### Choose the transcription device

Automatic selection is the default. You can force a device for testing or predictable operation:

```powershell
.\download-and-transcribe.ps1 -Device cuda
.\download-and-transcribe.ps1 -Device cpu -WhisperModel base
```

```bash
./download-and-transcribe.sh --device cuda
./download-and-transcribe.sh --device cpu --whisper-model base
```

The default Whisper model is `medium`. It works on CPU but can be slow; `base` or `small` is usually more practical without an NVIDIA GPU.

### Other useful options

Windows:

```powershell
.\download-and-transcribe.ps1 -CookiesFromBrowser chrome
.\download-and-transcribe.ps1 -DownloadSection "*00:00:00-00:10:00"
.\download-and-transcribe.ps1 -Language auto -WhisperModel large-v3
.\download-and-transcribe.ps1 -DryRun
```

Linux:

```bash
./download-and-transcribe.sh --cookies-from-browser firefox
./download-and-transcribe.sh --download-section "*00:00:00-00:10:00"
./download-and-transcribe.sh --language auto --whisper-model large-v3
./download-and-transcribe.sh --dry-run
```

## Use each tool separately

See the [downloader guide](media-downloader/README.md) and [transcriber guide](transcriber/README.md) for individual commands, options, outputs, and the review-learning workflow.

## Privacy and safety

The repository ignores URL lists, cookies, downloaded/archived media, transcripts, reviewed pairs, model weights, virtual environments, temporary audio, logs, and correction memory. Never commit or share browser cookies.

Transcription runs locally. Results can still contain private information or errors, so review important names, numbers, quotations, and claims before sharing.

Use the downloader only for media you own or have permission to save, and follow the relevant site terms and applicable law. The toolkit does not bypass DRM or access controls.

## Tests

Windows:

```powershell
python .\media-downloader\tests\test_media_downloader.py
.\media-downloader\tests\test-media-downloader.ps1
.\transcriber\tests\test-transcriber-static.ps1 -PythonExe python
```

Linux:

```bash
python3 media-downloader/tests/test_media_downloader.py
bash transcriber/tests/test-transcriber-static.sh
```

GitHub Actions runs offline tests on both Windows and Ubuntu. Real CPU/CUDA transcription tests require local model downloads and media samples.

## License

MIT. See [LICENSE](LICENSE).
