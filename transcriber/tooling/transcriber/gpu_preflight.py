"""Backward-compatible CUDA-only preflight entrypoint."""

import sys

from runtime_preflight import main


if __name__ == "__main__":
    if "--device" not in sys.argv and not any(arg.startswith("--device=") for arg in sys.argv):
        sys.argv.extend(["--device", "cuda"])
    raise SystemExit(main())
