# Transcriber Runtime

Implementation files for the local GPU transcriber.

## Components

- `console_utils.py` - makes Windows console output safe for Unicode media filenames
- `transcribe.py` - CUDA Whisper pipeline, quality gates, recovery stages, transcript rendering, source archival, and run reporting
- `learn_from_reviews.py` - builds local correction memory from reviewed transcript pairs
- `setup_gpu_env.ps1` - creates `.venv-gpu`, installs CUDA-enabled PyTorch and runtime dependencies, and runs preflight
- `gpu_preflight.py` - verifies Python, PyTorch CUDA, the GPU device, and `nvidia-smi`
- `gpu_utils.py` - shared CUDA/runtime path helpers
- `requirements.txt` - pinned non-PyTorch dependencies

## Generated state

These paths stay local and are ignored by Git:

- `.venv-gpu/`
- `models/`
- `work/`
- `corrections/*.json`

Model weights, temporary audio, correction memory, and environment files must not be committed.
