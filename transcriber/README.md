# Local Whisper Transcriber

Transcribe audio and video locally with OpenAI Whisper on a CUDA-capable NVIDIA GPU.

The pipeline is designed for long recordings: it tracks progress, retries failed files, checks for repetition and hallucination-like loops, falls back through recovery stages, writes Markdown transcripts, and archives source media only after a successful result. Audio is processed locally rather than uploaded to a cloud transcription service.

## Requirements

- Windows PowerShell 5.1 or PowerShell 7
- Python available as `python`
- an NVIDIA GPU with a current driver and working CUDA support
- enough disk space for the virtual environment, CUDA-enabled PyTorch packages, Whisper model weights, media, and transcripts

This implementation is GPU-only. The launcher runs a preflight and stops if CUDA is unavailable instead of silently falling back to a very slow CPU run.

The included setup defaults to the known-working PyTorch 2.8.0 CUDA 12.8 wheels. See `tooling/transcriber/setup_gpu_env.ps1` if your system requires a different matching PyTorch build.

## Quick start

1. Put audio or video files in `recordings/current/`.
2. Run:

   ```powershell
   .\run_transcribe.ps1
   ```

   You can also double-click `run_transcribe.bat`.

The first run creates `tooling/transcriber/.venv-gpu/`, installs the runtime, validates CUDA, and downloads the selected Whisper model when transcription starts.

## Inputs

Supported extensions:

- `.mp3`
- `.wav`
- `.m4a`
- `.aac`
- `.flac`
- `.ogg`
- `.webm`
- `.mp4`

With no `--input`, every supported file in `recordings/current/` is processed. To transcribe only one file:

```powershell
.\run_transcribe.ps1 --input recordings/current/example.m4a
```

For safety and predictable archiving, a supplied input must be inside `recordings/current/`.

## Common options

Use a different Whisper model:

```powershell
.\run_transcribe.ps1 --whisper-model large-v3
```

The default model is `medium`.

Enable language auto-detection:

```powershell
.\run_transcribe.ps1 --language auto
```

English (`en`) is the default. You can pass another Whisper language code.

Keep converted WAV and temporary files for debugging:

```powershell
.\run_transcribe.ps1 --keep-intermediates
```

Allow an emergency `medium` fallback after all recovery stages for a larger primary model fail:

```powershell
.\run_transcribe.ps1 --whisper-model large-v3 --allow-medium-fallback
```

## Outputs

- Markdown transcripts: `transcripts/`
- successfully processed source media: `recordings/archive/`
- run history: `docs/run_history.log`
- per-run reports: `docs/run_reports/`
- temporary/intermediate files: `tooling/transcriber/work/`
- local model cache: `tooling/transcriber/models/`

All generated and potentially private artifacts are ignored by Git.

## Quality and recovery behavior

The transcriber:

- converts media to a consistent 16 kHz audio stream
- estimates progress and remaining time
- retries each failed input once
- detects repeated sentences, repeated segment runs, and excessive repeated 8-grams
- uses full-file and chunked recovery stages when the first decode fails quality checks
- applies only bounded de-looping so cleanup cannot silently remove a large part of the transcript
- deletes a failed transcript instead of leaving it looking complete
- archives the source only after a transcript succeeds

Automated checks reduce common Whisper failure modes but do not guarantee factual accuracy. Review important transcripts and verify names, numbers, quotations, and claims against the recording or a primary source.

## Download and transcribe X Spaces or YouTube videos

From `media-downloader/`:

```powershell
.\scripts\download-media.ps1 -AudioOnly -OutputDir ..\transcriber\recordings\current
cd ..\transcriber
.\run_transcribe.ps1
```

For the combined workflow, run `download-and-transcribe.ps1` from the repository root.

## Learn recurring corrections

The optional review learner builds local correction memory from raw/final transcript pairs. It is not model fine-tuning.

See [docs/revision-learning.md](docs/revision-learning.md) for the workflow.

## Tests

Static and core tests do not install PyTorch or require a GPU:

```powershell
.\tests\test-transcriber-static.ps1
```

To include the CUDA preflight on a prepared machine:

```powershell
.\tests\test-transcriber-static.ps1 -IncludeGpuPreflight
```

A true end-to-end transcription test requires a CUDA-capable machine and a real sample in `recordings/current/`.
