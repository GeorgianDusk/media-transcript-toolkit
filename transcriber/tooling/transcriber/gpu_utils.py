"""Backward-compatible CUDA helpers.

New code should import runtime_utils, which supports both CUDA and CPU.
"""

from runtime_utils import get_torch_cuda_status, prepend_nvidia_runtime_paths

__all__ = ["get_torch_cuda_status", "prepend_nvidia_runtime_paths"]
