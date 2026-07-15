# Transcriber runtime

This folder contains the shared Windows/Linux Whisper runtime.

- `transcribe.py` - local transcription, recovery, quality checks, reports, and archival
- `runtime_utils.py` - automatic CPU/CUDA selection and runtime inspection
- `runtime_preflight.py` - validates the requested device
- `setup_env.ps1` / `setup_env.sh` - create OS/device-specific environments and install PyTorch plus runtime dependencies
- `learn_from_reviews.py` - builds local correction memory from reviewed transcript pairs
- `gpu_utils.py`, `gpu_preflight.py`, and `setup_gpu_env.ps1` - compatibility entrypoints for older CUDA-only usage

Generated environments, model weights, correction memory, work files, and reports are ignored by Git. Use the top-level launchers instead of invoking this folder directly unless troubleshooting.
