from __future__ import annotations

import os
import platform
import site
from pathlib import Path


VALID_DEVICES = {"auto", "cuda", "cpu"}


def prepend_nvidia_runtime_paths() -> list[str]:
    candidates: list[str] = []
    search_roots: list[str] = []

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

    unique = list(dict.fromkeys(candidates))
    if unique:
        current = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join(unique + ([current] if current else []))
    return unique


def get_torch_runtime_status(requested_device: str = "auto") -> dict:
    requested = requested_device.lower()
    if requested not in VALID_DEVICES:
        return {"ok": False, "requested_device": requested, "error": f"Unsupported device: {requested}"}

    prepend_nvidia_runtime_paths()
    try:
        import torch
    except Exception as exc:
        return {
            "ok": False,
            "requested_device": requested,
            "error": f"torch import failed: {exc}",
        }

    cuda_available = bool(torch.cuda.is_available())
    selected = "cuda" if requested == "auto" and cuda_available else ("cpu" if requested == "auto" else requested)
    if selected == "cuda" and not cuda_available:
        return {
            "ok": False,
            "requested_device": requested,
            "selected_device": selected,
            "torch_version": torch.__version__,
            "cuda_available": False,
            "error": "CUDA was requested but torch.cuda.is_available() returned False",
        }

    device_count = torch.cuda.device_count() if cuda_available else 0
    device_name = torch.cuda.get_device_name(0) if selected == "cuda" and device_count else None
    runtime_name = device_name if selected == "cuda" else (platform.processor() or platform.machine() or "CPU")
    return {
        "ok": True,
        "requested_device": requested,
        "selected_device": selected,
        "runtime_name": runtime_name,
        "torch_version": torch.__version__,
        "cuda_available": cuda_available,
        "cuda_device_count": device_count,
        "cuda_device_name": device_name,
    }


def get_torch_cuda_status() -> dict:
    """Compatibility helper retained for older callers."""
    return get_torch_runtime_status("cuda")
