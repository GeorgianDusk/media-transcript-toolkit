#!/usr/bin/env bash
set -euo pipefail

TEST_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
TOOL_ROOT="$(cd -- "$TEST_DIR/.." && pwd)"
RUNTIME_DIR="$TOOL_ROOT/tooling/transcriber"
PYTHON_BIN="${PYTHON_BIN:-python3}"

for script in console_utils.py runtime_preflight.py runtime_utils.py gpu_preflight.py gpu_utils.py learn_from_reviews.py transcribe.py; do
  "$PYTHON_BIN" -B -c "import pathlib,sys; p=pathlib.Path(sys.argv[1]); compile(p.read_text(encoding='utf-8'), str(p), 'exec')" "$RUNTIME_DIR/$script"
done

"$PYTHON_BIN" -B "$TEST_DIR/test_transcriber_core.py"
"$PYTHON_BIN" -B "$RUNTIME_DIR/learn_from_reviews.py" --help >/dev/null
echo "Transcriber static/core tests passed."
