import os
import site
from pathlib import Path


def prepend_nvidia_runtime_paths() -> list[str]:
    candidates: list[str] = []
    search_roots = []

    try:
        search_roots.extend(site.getsitepackages())
    except Exception:
        pass

    try:
        usersite = site.getusersitepackages()
        if usersite:
            search_roots.append(usersite)
    except Exception:
        pass

    for root in search_roots:
        nvidia_root = Path(root) / "nvidia"
        if not nvidia_root.exists():
            continue
        for bin_dir in nvidia_root.glob("*/bin"):
            if bin_dir.is_dir():
                candidates.append(str(bin_dir))

    unique_candidates: list[str] = []
    for path in candidates:
        if path not in unique_candidates:
            unique_candidates.append(path)

    if unique_candidates:
        current = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join(unique_candidates + [current]) if current else os.pathsep.join(unique_candidates)

    return unique_candidates


def get_torch_cuda_status() -> dict:
    try:
        import torch
    except Exception as exc:
        return {
            "ok": False,
            "error": f"torch import failed: {exc}",
        }

    available = torch.cuda.is_available()
    device_count = torch.cuda.device_count() if available else 0
    device_name = torch.cuda.get_device_name(0) if available and device_count > 0 else None

    status = {
        "ok": bool(available),
        "torch_version": torch.__version__,
        "cuda_available": bool(available),
        "cuda_device_count": device_count,
        "cuda_device_name": device_name,
    }
    if not available:
        status["error"] = "torch.cuda.is_available() returned False"
    return status
