#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEVICE="${1:-}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
TORCH_VERSION="${TORCH_VERSION:-2.8.0}"
WHISPER_VERSION="${WHISPER_VERSION:-20250625}"
ENV_ROOT="${MEDIA_TRANSCRIPT_TOOLKIT_ENV_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/media-transcript-toolkit}"

if [[ "$DEVICE" != "cuda" && "$DEVICE" != "cpu" ]]; then
  echo "Usage: $0 <cuda|cpu>" >&2
  exit 2
fi
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "ERROR: $PYTHON_BIN was not found. Install Python 3 or set PYTHON_BIN." >&2
  exit 1
fi

VENV_DIR="$ENV_ROOT/transcriber-$DEVICE"
VENV_PYTHON="$VENV_DIR/bin/python"
if [[ "$DEVICE" == "cuda" ]]; then
  TORCH_INDEX_URL="${CUDA_INDEX_URL:-https://download.pytorch.org/whl/cu128}"
else
  TORCH_INDEX_URL="${CPU_INDEX_URL:-https://download.pytorch.org/whl/cpu}"
fi

echo "Device=$DEVICE"
echo "VenvDir=$VENV_DIR"
echo "TorchIndexUrl=$TORCH_INDEX_URL"
mkdir -p "$ENV_ROOT"

if [[ ! -x "$VENV_PYTHON" ]]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR" || {
    echo "ERROR: Could not create the virtual environment. On Ubuntu/Debian install python3-venv." >&2
    exit 1
  }
fi

"$VENV_PYTHON" -m pip install --upgrade pip
"$VENV_PYTHON" -m pip install --index-url "$TORCH_INDEX_URL" "torch==$TORCH_VERSION"
if [[ "$DEVICE" == "cpu" ]]; then
  "$VENV_PYTHON" -m pip install -r "$SCRIPT_DIR/requirements-cpu.txt"
  "$VENV_PYTHON" -m pip install --no-deps "openai-whisper==$WHISPER_VERSION"
else
  "$VENV_PYTHON" -m pip install -r "$SCRIPT_DIR/requirements.txt"
fi
"$VENV_PYTHON" "$SCRIPT_DIR/runtime_preflight.py" --device "$DEVICE"

echo "Environment is ready: $VENV_DIR"
