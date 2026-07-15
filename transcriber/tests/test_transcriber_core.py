from __future__ import annotations

import importlib.util
from pathlib import Path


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

    raw_body = learner.extract_transcript_body(raw)
    final_body = learner.extract_transcript_body(final)
    candidates = learner.collect_replacement_candidates(raw_body, final_body)

    assert candidates[("block jane", "blockchain", "phrase")] == 1


def test_safe_phrase_filter() -> None:
    learner = load_module("learn_from_reviews_filter", TRANSCRIBER_DIR / "learn_from_reviews.py")

    assert learner.is_safe_phrase("blockchain")
    assert not learner.is_safe_phrase("12345")
    assert not learner.is_safe_phrase("??")


if __name__ == "__main__":
    test_revision_learning_candidates()
    test_safe_phrase_filter()
    print("transcriber core tests passed")
