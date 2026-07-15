from __future__ import annotations

import importlib.util
import io
from pathlib import Path
import sys
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
TRANSCRIBER_DIR = ROOT / "tooling" / "transcriber"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_revision_learning_candidates() -> None:
    learner = load_module("learn_from_reviews", TRANSCRIBER_DIR / "learn_from_reviews.py")
    raw = "## Transcript\nThe speaker described a block jane architecture."
    final = "## Transcript\nThe speaker described a blockchain architecture."
    candidates = learner.collect_replacement_candidates(
        learner.extract_transcript_body(raw), learner.extract_transcript_body(final)
    )
    assert candidates[("block jane", "blockchain", "phrase")] == 1


def test_safe_phrase_filter() -> None:
    learner = load_module("learn_from_reviews_filter", TRANSCRIBER_DIR / "learn_from_reviews.py")
    assert learner.is_safe_phrase("blockchain")
    assert not learner.is_safe_phrase("12345")
    assert not learner.is_safe_phrase("??")


def test_unicode_console_configuration() -> None:
    console_utils = load_module("console_utils_test", TRANSCRIBER_DIR / "console_utils.py")
    sample = "twitter" + chr(0xFF1A) + "spaces"
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252")
    console_utils.configure_text_stream(stream)
    stream.write(sample)
    stream.flush()
    assert raw.getvalue().decode("utf-8") == sample


def test_runtime_device_selection() -> None:
    runtime_utils = load_module("runtime_utils_test", TRANSCRIBER_DIR / "runtime_utils.py")
    original_torch = sys.modules.get("torch")
    try:
        fake_cuda = SimpleNamespace(
            is_available=lambda: True,
            device_count=lambda: 1,
            get_device_name=lambda _index: "Test NVIDIA GPU",
        )
        sys.modules["torch"] = SimpleNamespace(__version__="test", cuda=fake_cuda)
        assert runtime_utils.get_torch_runtime_status("auto")["selected_device"] == "cuda"
        assert runtime_utils.get_torch_runtime_status("cpu")["selected_device"] == "cpu"

        fake_cuda.is_available = lambda: False
        assert runtime_utils.get_torch_runtime_status("auto")["selected_device"] == "cpu"
        assert not runtime_utils.get_torch_runtime_status("cuda")["ok"]
    finally:
        if original_torch is None:
            sys.modules.pop("torch", None)
        else:
            sys.modules["torch"] = original_torch


if __name__ == "__main__":
    test_revision_learning_candidates()
    test_safe_phrase_filter()
    test_unicode_console_configuration()
    test_runtime_device_selection()
    print("transcriber core tests passed")
