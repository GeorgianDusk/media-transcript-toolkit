#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
URLS_FILE="$ROOT_DIR/media-downloader/urls.txt"
WHISPER_MODEL="medium"
LANGUAGE="en"
DEVICE="auto"
DOWNLOADER_ARGS=()
TRANSCRIBER_ARGS=()
DRY_RUN=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --urls-file) URLS_FILE="$2"; shift 2 ;;
    --cookies-file|--cookies-from-browser|--yt-dlp-path|--ffmpeg-path|--download-section)
      DOWNLOADER_ARGS+=("$1" "$2"); shift 2 ;;
    --whisper-model) WHISPER_MODEL="$2"; shift 2 ;;
    --language) LANGUAGE="$2"; shift 2 ;;
    --device) DEVICE="$2"; shift 2 ;;
    --no-cookies|--allow-any-site|--allow-playlists) DOWNLOADER_ARGS+=("$1"); shift ;;
    --allow-medium-fallback|--keep-intermediates) TRANSCRIBER_ARGS+=("$1"); shift ;;
    --dry-run) DRY_RUN=true; DOWNLOADER_ARGS+=("--dry-run"); shift ;;
    -h|--help)
      echo "Usage: ./download-and-transcribe.sh [--urls-file FILE] [--device auto|cuda|cpu] [--whisper-model MODEL] [--language CODE] [downloader options]"
      exit 0 ;;
    *) echo "ERROR: Unknown option: $1" >&2; exit 2 ;;
  esac
done

echo "Step 1 of 2: download audio"
bash "$ROOT_DIR/media-downloader/scripts/download-media.sh" \
  --urls-file "$URLS_FILE" \
  --output-dir "$ROOT_DIR/transcriber/recordings/current" \
  --audio-only \
  "${DOWNLOADER_ARGS[@]}"

if [[ "$DRY_RUN" == true ]]; then
  echo "Dry run complete. Transcription was not started."
  exit 0
fi

echo
echo "Step 2 of 2: transcribe downloaded audio"
exec bash "$ROOT_DIR/transcriber/run_transcribe.sh" \
  --device "$DEVICE" \
  --whisper-model "$WHISPER_MODEL" \
  --language "$LANGUAGE" \
  "${TRANSCRIBER_ARGS[@]}"
