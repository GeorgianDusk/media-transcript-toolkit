from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys

from runtime_utils import get_torch_runtime_status, prepend_nvidia_runtime_paths


def probe_nvidia_smi() -> dict:
    if not shutil.which("nvidia-smi"):
        return {"ok": False, "error": "nvidia-smi not found"}
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            check=True,
        )
        return {"ok": True, "rows": [line.strip() for line in proc.stdout.splitlines() if line.strip()]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate CPU or CUDA readiness for the local transcriber.")
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--json", action="store_true", help="Emit JSON only.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    added_paths = prepend_nvidia_runtime_paths()
    torch_status = get_torch_runtime_status(args.device)
    smi_status = probe_nvidia_smi()
    result = {
        "ok": bool(torch_status.get("ok")),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "executable": sys.executable,
        "added_runtime_paths": added_paths,
        "torch": torch_status,
        "nvidia_smi": smi_status,
    }

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"python={result['python']}")
        print(f"platform={result['platform']}")
        print(f"executable={result['executable']}")
        print(f"device_ok={result['ok']}")
        print(f"requested_device={torch_status.get('requested_device')}")
        print(f"selected_device={torch_status.get('selected_device')}")
        print(f"runtime={torch_status.get('runtime_name')}")
        print(f"torch_version={torch_status.get('torch_version')}")
        print(f"cuda_available={torch_status.get('cuda_available')}")
        if not result["ok"]:
            print(f"runtime_error={torch_status.get('error')}")
        print(f"nvidia_smi_ok={smi_status.get('ok')}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
