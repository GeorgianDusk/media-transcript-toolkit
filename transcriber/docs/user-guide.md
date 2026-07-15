# Transcriber User Guide

## One-command run

Put supported audio or video files in:

```text
recordings/current/
```

Then run:

```powershell
.\run_transcribe.ps1
```

The launcher creates or repairs the local GPU environment when needed, verifies CUDA, and starts the transcription pipeline. It stops if GPU support is unavailable.

## One file

```powershell
.\run_transcribe.ps1 --input recordings/current/example.m4a
```

The input must be inside `recordings/current/`.

## Results

- transcripts: `transcripts/`
- processed source files: `recordings/archive/`
- run summaries: `docs/run_reports/`
- run history: `docs/run_history.log`

The source file moves to the archive only after its transcript is successfully written. Generated outputs are ignored by Git.

## Quality note

The recovery ladder and repetition checks reduce common Whisper loops and low-quality output, but transcription is never a perfect source of truth. Review names, numbers, quotations, and important claims against the recording.
