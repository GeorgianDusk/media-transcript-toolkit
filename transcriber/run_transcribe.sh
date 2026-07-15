#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_DIR="$SCRIPT_DIR/tooling/transcriber"
ENV_ROOT="${MEDIA_TRANSCRIPT_TOOLKIT_ENV_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/media-transcript-toolkit}"
REQUESTED_DEVICE="auto"
ARGS=("$@")

for ((i=0; i<${#ARGS[@]}; i++)); do
  if [[ "${ARGS[$i]}" == "--device" && $((i + 1)) -lt ${#ARGS[@]} ]]; then
    REQUESTED_DEVICE="${ARGS[$((i + 1))]}"
  elif [[ "${ARGS[$i]}" == --device=* ]]; then
    REQUESTED_DEVICE="${ARGS[$i]#--device=}"
  fi
done

if [[ "$REQUESTED_DEVICE" != "auto" && "$REQUESTED_DEVICE" != "cuda" && "$REQUESTED_DEVICE" != "cpu" ]]; then
  echo "ERROR: --device must be auto, cuda, or cpu." >&2
  exit 2
fi

if [[ "$REQUESTED_DEVICE" == "auto" ]]; then
  if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then SELECTED_DEVICE="cuda"; else SELECTED_DEVICE="cpu"; fi
else
  SELECTED_DEVICE="$REQUESTED_DEVICE"
fi

venv_python() {
  printf '%s/transcriber-%s/bin/python' "$ENV_ROOT" "$1"
}

environment_healthy() {
  local python_path="$1"
  local device="$2"
  [[ -x "$python_path" ]] || return 1
  "$python_path" -c "import torch, whisper, soundfile, imageio_ffmpeg" >/dev/null 2>&1 || return 1
  "$python_path" "$RUNTIME_DIR/runtime_preflight.py" --device "$device" --json >/dev/null 2>&1
}

prepare_environment() {
  local device="$1"
  local python_path
  python_path="$(venv_python "$device")"
  if ! environment_healthy "$python_path" "$device"; then
    echo "Bootstrapping $device transcriber environment..."
    bash "$RUNTIME_DIR/setup_env.sh" "$device"
  fi
  environment_healthy "$python_path" "$device"
}

if ! prepare_environment "$SELECTED_DEVICE"; then
  if [[ "$REQUESTED_DEVICE" == "auto" && "$SELECTED_DEVICE" == "cuda" ]]; then
    echo "CUDA initialization failed; automatically falling back to CPU." >&2
    SELECTED_DEVICE="cpu"
    prepare_environment "$SELECTED_DEVICE"
  else
    echo "ERROR: $SELECTED_DEVICE environment setup or preflight failed." >&2
    exit 1
  fi
fi

VENV_PYTHON="$(venv_python "$SELECTED_DEVICE")"
echo "Selected transcription device: $SELECTED_DEVICE"
"$VENV_PYTHON" "$RUNTIME_DIR/runtime_preflight.py" --device "$SELECTED_DEVICE"

HAS_DEVICE_ARG=false
for arg in "${ARGS[@]}"; do
  if [[ "$arg" == "--device" || "$arg" == --device=* ]]; then HAS_DEVICE_ARG=true; fi
done
if [[ "$HAS_DEVICE_ARG" == false ]]; then ARGS+=("--device" "$SELECTED_DEVICE"); fi

exec "$VENV_PYTHON" "$RUNTIME_DIR/transcribe.py" "${ARGS[@]}"
