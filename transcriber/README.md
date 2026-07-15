# Local Whisper Transcriber

Transcribe audio and video locally with OpenAI Whisper on Windows or Linux. The launcher automatically uses an NVIDIA CUDA GPU when available and falls back to CPU when it is not.

The pipeline tracks progress, retries failed files, detects repetition and loop-like output, uses recovery stages, writes Markdown transcripts, and archives source media only after success. Audio is processed locally.

## Requirements

- Windows with PowerShell 5.1+ or Linux with Bash
- Python 3 (`python3-venv` is needed on Ubuntu/Debian)
- `ffmpeg`
- optional: an NVIDIA GPU and current driver
- enough disk space for PyTorch, model weights, media, and transcripts

The setup uses known-working PyTorch 2.8.0 CPU or CUDA 12.8 wheels. CPU and CUDA are installed separately. Linux environments live in the user cache to avoid slow or incompatible virtual environments when the repository is on `/mnt/c`; override the cache root with `MEDIA_TRANSCRIPT_TOOLKIT_ENV_DIR` if needed.

## Quick start

Put audio or video files in `recordings/current/`, then run:

```powershell
.\run_transcribe.ps1
```

```bash
./run_transcribe.sh
```

The default `auto` mode chooses CUDA when its runtime passes preflight, otherwise CPU. The first run installs the selected environment and downloads the Whisper model.

## Device selection

Force CUDA:

```powershell
.\run_transcribe.ps1 -Device cuda
```

```bash
./run_transcribe.sh --device cuda
```

Force CPU:

```powershell
.\run_transcribe.ps1 -Device cpu --whisper-model base
```

```bash
./run_transcribe.sh --device cpu --whisper-model base
```

The default `medium` model prioritizes accuracy but can be slow on CPU. `base` or `small` is a practical CPU starting point.

## Inputs and options

Supported extensions: `.mp3`, `.wav`, `.m4a`, `.aac`, `.flac`, `.ogg`, `.webm`, and `.mp4`.

Without `--input`, all supported files in `recordings/current/` are processed. A supplied input must stay inside that folder:

```text
--input recordings/current/example.m4a
--language auto
--whisper-model small
--keep-intermediates
--allow-medium-fallback
```

Windows launcher-only device syntax is `-Device auto|cuda|cpu`; Linux uses `--device auto|cuda|cpu`.

## Outputs

- transcripts: `transcripts/`
- successfully processed sources: `recordings/archive/`
- run history: `docs/run_history.log`
- per-run reports: `docs/run_reports/`
- temporary files: `tooling/transcriber/work/`
- model cache: `tooling/transcriber/models/`
- Windows environments: `tooling/transcriber/.venv-windows-<device>/`
- Linux environments: `${XDG_CACHE_HOME:-~/.cache}/media-transcript-toolkit/transcriber-<device>/`

All generated and potentially private artifacts are ignored by Git.

## Quality and review

The recovery ladder and repetition checks reduce common Whisper failures but do not guarantee factual accuracy. Review important names, numbers, quotations, and claims against the recording.

The optional review learner builds local correction memory from raw/final transcript pairs; it is not model fine-tuning. See [docs/revision-learning.md](docs/revision-learning.md).

## Tests

Windows:

```powershell
.\tests\test-transcriber-static.ps1 -PythonExe python
.\tests\test-transcriber-static.ps1 -PythonExe .\tooling\transcriber\.venv-windows-cpu\Scripts\python.exe -IncludeRuntimePreflight cpu
```

Linux:

```bash
bash tests/test-transcriber-static.sh
```

Static tests do not install PyTorch. A true end-to-end test requires a prepared CPU or CUDA environment and real media.
