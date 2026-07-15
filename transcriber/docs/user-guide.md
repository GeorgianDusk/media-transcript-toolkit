# Transcriber User Guide

Put supported audio or video files in `recordings/current/`, then run the Windows or Linux launcher:

```powershell
.\run_transcribe.ps1
```

```bash
./run_transcribe.sh
```

The default device is `auto`: CUDA is selected when an NVIDIA runtime passes preflight, otherwise the launcher prepares and uses CPU. Force a runtime with `-Device cpu|cuda` on Windows or `--device cpu|cuda` on Linux.

For CPU use, `--whisper-model base` or `small` is usually more practical than the default `medium` model.

To process one file:

```text
--input recordings/current/example.m4a
```

The input must be inside `recordings/current/`. Results go to `transcripts/`; successfully processed media moves to `recordings/archive/`; run summaries go to `docs/run_reports/` and `docs/run_history.log`.

The recovery ladder and repetition checks reduce common Whisper loops, but transcription is never a perfect source of truth. Review names, numbers, quotations, and important claims against the recording.
