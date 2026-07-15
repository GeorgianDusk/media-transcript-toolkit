import argparse
import json
import platform
import subprocess
import sys

from gpu_utils import get_torch_cuda_status, prepend_nvidia_runtime_paths


def probe_nvidia_smi() -> dict:
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            check=True,
        )
        rows = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
        return {"ok": True, "rows": rows}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate CUDA readiness for the production transcriber.")
    parser.add_argument("--json", action="store_true", help="Emit JSON only.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    added_paths = prepend_nvidia_runtime_paths()
    torch_status = get_torch_cuda_status()
    smi_status = probe_nvidia_smi()

    result = {
        "python": platform.python_version(),
        "executable": sys.executable,
        "added_runtime_paths": added_paths,
        "torch": torch_status,
        "nvidia_smi": smi_status,
    }

    ok = bool(torch_status.get("ok"))
    result["ok"] = ok

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"python={result['python']}")
        print(f"executable={result['executable']}")
        print(f"added_runtime_paths={len(added_paths)}")
        print(f"torch_cuda_ok={torch_status.get('ok')}")
        if torch_status.get("ok"):
            print(f"torch_version={torch_status.get('torch_version')}")
            print(f"cuda_device={torch_status.get('cuda_device_name')}")
        else:
            print(f"torch_error={torch_status.get('error')}")

        print(f"nvidia_smi_ok={smi_status.get('ok')}")
        if smi_status.get("ok"):
            print(f"nvidia_smi_rows={smi_status.get('rows')}")
        else:
            print(f"nvidia_smi_error={smi_status.get('error')}")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
