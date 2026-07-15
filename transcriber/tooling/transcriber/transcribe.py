import argparse
import importlib
import json
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import traceback
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Callable, TextIO

import imageio_ffmpeg
import soundfile as sf

from console_utils import configure_console_streams
from runtime_utils import get_torch_runtime_status, prepend_nvidia_runtime_paths

configure_console_streams()

TOOL_VERSION = "v4.2.0"

SUPPORTED_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".webm", ".mp4"}

PROGRESS_UPDATE_SECONDS = 1.0
PROGRESS_BAR_WIDTH = 28
ETA_EMA_ALPHA = 0.25
MIN_SPEED_EPSILON = 1e-6

DEFAULT_MAX_PARAGRAPH_CHARS = 800
LONG_SENTENCE_MIN_CHARS = 60
NGRAM_SIZE = 8

LONG_SENTENCE_REPEAT_FAIL = 8
CONSECUTIVE_IDENTICAL_FAIL = 4
MAX_8GRAM_REPEAT_FAIL = 20
REPEATED_8GRAM_RATIO_FAIL = 0.15
DELOOP_MAX_SENTENCE_REPEAT = 2
DELOOP_MAX_REMOVAL_RATIO = 0.05

CHUNK_SECONDS = 300
CHUNK_OVERLAP_SECONDS = 1

INVALID_WINDOWS_CHARS = re.compile(r"[<>:\"/\\|?*\x00-\x1F]")
WHITESPACE_RE = re.compile(r"\s+")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
TOKEN_RE = re.compile(r"[a-z0-9']+")


SCRIPT_DIR = Path(__file__).resolve().parent
if SCRIPT_DIR.name == "transcriber" and SCRIPT_DIR.parent.name == "tooling":
    ROOT_DIR = SCRIPT_DIR.parent.parent
else:
    ROOT_DIR = SCRIPT_DIR

TOOLING_DIR = ROOT_DIR / "tooling" / "transcriber"
MODELS_DIR = TOOLING_DIR / "models"
CORRECTIONS_DIR = TOOLING_DIR / "corrections"
CORRECTION_MEMORY_PATH = CORRECTIONS_DIR / "correction_memory.json"
DOCS_DIR = ROOT_DIR / "docs"
RUNS_DIR = DOCS_DIR / "run_reports"
RUN_HISTORY_LOG = DOCS_DIR / "run_history.log"
WORK_DIR = TOOLING_DIR / "work"
RECORDINGS_CURRENT_DIR = ROOT_DIR / "recordings" / "current"
RECORDINGS_ARCHIVE_DIR = ROOT_DIR / "recordings" / "archive"
TRANSCRIPTS_DIR = ROOT_DIR / "transcripts"

CORRECTION_MIN_COUNT = 2
CORRECTION_MAX_REPLACEMENTS_PER_TRANSCRIPT = 400
CORRECTION_MAX_APPLY_RATIO = 0.03


@dataclass
class StageConfig:
    stage_id: str
    model_name: str
    mode: str
    decode_options: dict[str, Any]


@dataclass
class ChunkMeta:
    index: int
    start_sample: int
    end_sample: int
    unique_start_seconds: float
    unique_duration_seconds: float


@dataclass
class StageAttempt:
    stage_id: str
    model_name: str
    mode: str
    detected_language: str | None
    normalized_sentences: list[str]
    quality_metrics_before: dict[str, Any]
    quality_metrics_after: dict[str, Any]
    quality_pass: bool
    fail_reasons: list[str]
    normalization_applied: bool
    normalization_removed_ratio: float
    final_speed_x: float
    eta_prior_source: str
    eta_prior_speed_x: float
    chunk_sentence_lists: list[list[str]] | None = None
    suspect_chunk_indices: list[int] | None = None


@dataclass
class CorrectionRule:
    source: str
    target: str
    count: int
    level: str
    pattern: re.Pattern[str]


class PipelineError(RuntimeError):
    def __init__(
        self,
        input_path: Path,
        transcript_target: Path,
        archive_target: Path,
        message: str,
    ):
        super().__init__(message)
        self.input_path = input_path
        self.transcript_target = transcript_target
        self.archive_target = archive_target


class AdaptiveProgress:
    def __init__(
        self,
        label: str,
        total_audio_seconds: float,
        prior_speed_x: float,
        prior_source: str,
        update_interval_seconds: float = PROGRESS_UPDATE_SECONDS,
        bar_width: int = PROGRESS_BAR_WIDTH,
    ):
        self.label = label
        self.total_audio_seconds = max(total_audio_seconds, 0.0)
        self.prior_speed_x = max(prior_speed_x, MIN_SPEED_EPSILON)
        self.prior_source = prior_source
        self.update_interval_seconds = update_interval_seconds
        self.bar_width = bar_width

        self._use_carriage = sys.stdout.isatty()
        self._started_at = perf_counter()
        self._last_emit = 0.0
        self._smoothed_speed_x = self.prior_speed_x
        self._final_speed_x = self.prior_speed_x
        self._max_displayed_processed_audio_seconds = 0.0
        self._max_real_processed_audio_seconds = 0.0

    def _emit(self, message: str) -> None:
        if self._use_carriage:
            sys.stdout.write("\r" + message.ljust(140))
            sys.stdout.flush()
        else:
            print(message, flush=True)

    def _elapsed(self) -> float:
        return max(perf_counter() - self._started_at, 0.0)

    def update(self, processed_audio_seconds: float, force: bool = False) -> None:
        elapsed = self._elapsed()
        raw_processed = min(max(processed_audio_seconds, 0.0), self.total_audio_seconds)
        self._max_real_processed_audio_seconds = max(self._max_real_processed_audio_seconds, raw_processed)

        # Use elapsed-time projection only while real callback progress is still zero.
        if self._max_real_processed_audio_seconds > 0:
            processed = self._max_real_processed_audio_seconds
        else:
            projected = min(self.total_audio_seconds, elapsed * self._smoothed_speed_x)
            processed = projected

        self._max_displayed_processed_audio_seconds = max(self._max_displayed_processed_audio_seconds, processed)
        processed = self._max_displayed_processed_audio_seconds

        if elapsed > 0 and self._max_real_processed_audio_seconds > 0:
            measured_speed_x = max(self._max_real_processed_audio_seconds / elapsed, MIN_SPEED_EPSILON)
            self._smoothed_speed_x = (
                ETA_EMA_ALPHA * measured_speed_x + (1.0 - ETA_EMA_ALPHA) * self._smoothed_speed_x
            )
            self._final_speed_x = measured_speed_x
        elif elapsed > 0 and processed > 0:
            self._final_speed_x = max(processed / elapsed, MIN_SPEED_EPSILON)

        now = perf_counter()
        if not force and (now - self._last_emit) < self.update_interval_seconds:
            return
        self._last_emit = now

        if self.total_audio_seconds <= 0:
            ratio = 0.0
            eta_seconds = None
        else:
            ratio = min(processed / self.total_audio_seconds, 1.0)
            remaining = max(self.total_audio_seconds - processed, 0.0)
            eta_seconds = remaining / max(self._smoothed_speed_x, MIN_SPEED_EPSILON)

        filled = int(ratio * self.bar_width)
        bar = "#" * filled + "-" * (self.bar_width - filled)
        if ratio >= 1.0 and not force:
            line = (
                f"{self.label} [{bar}] {ratio * 100:5.1f}% "
                f"elapsed {format_duration(elapsed)} finalizing decode... "
                f"speed {self._smoothed_speed_x:.2f}x"
            )
        else:
            line = (
                f"{self.label} [{bar}] {ratio * 100:5.1f}% "
                f"elapsed {format_duration(elapsed)} ETA {format_duration(eta_seconds)} "
                f"speed {self._smoothed_speed_x:.2f}x"
            )
        self._emit(line)

    def finish(self) -> float:
        self.update(self.total_audio_seconds, force=True)
        elapsed = self._elapsed()
        line = (
            f"{self.label} done in {format_duration(elapsed)} "
            f"speed {self._final_speed_x:.2f}x (eta_prior={self.prior_source}:{self.prior_speed_x:.2f}x)"
        )
        self._emit(line)
        if self._use_carriage:
            sys.stdout.write("\n")
            sys.stdout.flush()
        return self._final_speed_x


class TqdmProgressPatch:
    def __init__(self, callback: Callable[[float, float, float], None]):
        self.callback = callback
        self._module = None
        self._original = None

    def __enter__(self):
        whisper_transcribe_module = importlib.import_module("whisper.transcribe")

        self._module = whisper_transcribe_module
        self._original = whisper_transcribe_module.tqdm.tqdm
        callback = self.callback
        original_tqdm = self._original

        def patched_tqdm(*args, **kwargs):
            bar = original_tqdm(*args, **kwargs)
            original_update = bar.update
            original_refresh = bar.refresh
            original_close = bar.close

            def wrapped_update(n=1):
                result = original_update(n)
                total = float(bar.total or 0.0)
                elapsed = float(bar.format_dict.get("elapsed") or 0.0)
                callback(float(bar.n), total, elapsed)
                return result

            def wrapped_refresh(*r_args, **r_kwargs):
                result = original_refresh(*r_args, **r_kwargs)
                total = float(bar.total or 0.0)
                elapsed = float(bar.format_dict.get("elapsed") or 0.0)
                callback(float(bar.n), total, elapsed)
                return result

            def wrapped_close(*c_args, **c_kwargs):
                total = float(bar.total or 0.0)
                elapsed = float(bar.format_dict.get("elapsed") or 0.0)
                callback(float(bar.n), total, elapsed)
                result = original_close(*c_args, **c_kwargs)
                callback(float(bar.n), total, elapsed)
                return result

            bar.update = wrapped_update
            bar.refresh = wrapped_refresh
            bar.close = wrapped_close
            return bar

        self._module.tqdm.tqdm = patched_tqdm
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._module is not None and self._original is not None:
            self._module.tqdm.tqdm = self._original


class ModelStore:
    def __init__(self, device: str):
        self._cache: dict[str, Any] = {}
        self.device = device

    def get(self, model_name: str):
        import whisper

        if model_name not in self._cache:
            self._cache[model_name] = whisper.load_model(
                model_name,
                device=self.device,
                download_root=str(MODELS_DIR),
            )
        return self._cache[model_name]


def log(message: str) -> None:
    print(message, flush=True)


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    total = max(0, int(round(seconds)))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def write_run_log_line(handle: TextIO, message: str) -> None:
    handle.write(message.rstrip() + "\n")
    handle.flush()


def write_run_log_multiline(handle: TextIO, prefix: str, text: str) -> None:
    for line in text.splitlines():
        write_run_log_line(handle, f"{prefix}{line}")


def write_event(handle: TextIO | None, message: str) -> None:
    log(message)
    if handle is not None:
        write_run_log_line(handle, message)


def to_display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT_DIR.resolve()))
    except ValueError:
        return str(path)


def sanitize_windows_name(value: str) -> str:
    cleaned = INVALID_WINDOWS_CHARS.sub("_", value)
    cleaned = cleaned.rstrip(" .")
    return cleaned if cleaned else "transcript"


def normalize_whitespace(text: str) -> str:
    return WHITESPACE_RE.sub(" ", text).strip()


def ensure_directories() -> None:
    TOOLING_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    CORRECTIONS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    RECORDINGS_CURRENT_DIR.mkdir(parents=True, exist_ok=True)
    RECORDINGS_ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)


def require_runtime(requested_device: str) -> tuple[str, str]:
    prepend_nvidia_runtime_paths()
    status = get_torch_runtime_status(requested_device)
    if not status["ok"]:
        raise RuntimeError(
            f"The requested transcription device '{requested_device}' is unavailable. "
            "Run through the Windows or Linux launcher so the matching environment can be prepared. "
            f"Details: {status.get('error', 'runtime preflight failed')}"
        )
    return str(status["selected_device"]), str(status.get("runtime_name") or status["selected_device"])


def path_in_current(input_path: Path) -> bool:
    try:
        input_path.resolve().relative_to(RECORDINGS_CURRENT_DIR.resolve())
        return True
    except ValueError:
        return False


def is_supported_audio_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS


def resolve_input_path(input_arg: str) -> Path:
    input_path = Path(input_arg)
    if not input_path.is_absolute():
        input_path = (ROOT_DIR / input_path).resolve()
    else:
        input_path = input_path.resolve()

    if not input_path.exists() or not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not path_in_current(input_path):
        raise ValueError("Input must be inside recordings/current. Archived files are not accepted.")
    if not is_supported_audio_file(input_path):
        raise ValueError(
            f"Unsupported extension for input '{input_path.name}'. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    return input_path


def discover_current_inputs() -> list[Path]:
    return sorted(
        [path.resolve() for path in RECORDINGS_CURRENT_DIR.iterdir() if is_supported_audio_file(path)],
        key=lambda path: path.name.lower(),
    )


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix
    for idx in range(1, 1000):
        candidate = path.with_name(f"{stem}_{idx:02d}{suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Could not allocate unique path for {path}")


def build_transcript_path(input_path: Path, now: datetime) -> Path:
    date_token = now.strftime("%d%m%Y")
    name_token = sanitize_windows_name(input_path.stem)
    target = TRANSCRIPTS_DIR / f"{date_token}_{name_token}.md"
    return unique_path(target)


def build_archive_path(input_path: Path) -> Path:
    archive_name = sanitize_windows_name(input_path.name)
    target = RECORDINGS_ARCHIVE_DIR / archive_name
    return unique_path(target)


def run_ffmpeg_to_wav(input_path: Path, wav_path: Path) -> None:
    ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_path,
        "-y",
        "-i",
        str(input_path),
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(wav_path),
    ]
    try:
        subprocess.run(
            cmd,
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        tail = (exc.stderr or "").strip().splitlines()[-10:]
        raise RuntimeError("ffmpeg conversion failed:\n" + "\n".join(tail)) from exc


def load_audio_from_wav(wav_path: Path) -> tuple[Any, int]:
    audio, sr = sf.read(wav_path, dtype="float32")
    if getattr(audio, "ndim", 1) > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        raise ValueError(f"Expected 16000Hz audio, got {sr}Hz")
    return audio, sr


def get_audio_duration_seconds(wav_path: Path) -> float | None:
    try:
        info = sf.info(wav_path)
        if info.samplerate:
            return info.frames / info.samplerate
    except Exception:
        return None
    return None


def get_default_speed_prior(model_name: str) -> float:
    if model_name.startswith("large"):
        return 0.30
    if model_name.startswith("medium"):
        return 0.75
    return 1.00


def parse_attempt_success_speed(line: str) -> float | None:
    duration_match = re.search(r"duration_seconds=([0-9.]+)", line)
    audio_match = re.search(r"audio_duration_seconds=([0-9.]+)", line)
    if not duration_match or not audio_match:
        return None
    duration = float(duration_match.group(1))
    audio_seconds = float(audio_match.group(1))
    if duration <= 0 or audio_seconds <= 0:
        return None
    return audio_seconds / duration


def get_historical_speed_prior(model_name: str, runtime_name: str | None) -> tuple[float, str]:
    if not RUN_HISTORY_LOG.exists():
        return get_default_speed_prior(model_name), "default"

    samples: list[float] = []
    current_model: str | None = None
    current_runtime: str | None = None

    with RUN_HISTORY_LOG.open("r", encoding="utf-8", errors="ignore") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("whisper_model="):
                current_model = line.split("=", 1)[1]
                continue
            if line.startswith("runtime=") or line.startswith("gpu="):
                current_runtime = line.split("=", 1)[1]
                continue

            if "attempt_end " in line and "status=success" in line:
                speed = parse_attempt_success_speed(line)
                if speed is None:
                    continue
                if current_model != model_name:
                    continue
                if runtime_name and current_runtime and current_runtime != runtime_name:
                    continue
                samples.append(speed)
                continue

            if line.startswith("summary.final_speed_x="):
                try:
                    speed = float(line.split("=", 1)[1])
                except ValueError:
                    continue
                if speed <= 0:
                    continue
                if current_model != model_name:
                    continue
                if runtime_name and current_runtime and current_runtime != runtime_name:
                    continue
                samples.append(speed)

    if samples:
        return statistics.median(samples), "historical"
    return get_default_speed_prior(model_name), "default"


def compile_correction_pattern(source: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(source)}(?!\w)", flags=re.IGNORECASE)


def load_correction_rules(min_count: int = CORRECTION_MIN_COUNT) -> list[CorrectionRule]:
    if not CORRECTION_MEMORY_PATH.exists():
        return []

    try:
        payload = json.loads(CORRECTION_MEMORY_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        log(f"warning=failed_to_load_correction_memory path={CORRECTION_MEMORY_PATH} error={exc}")
        return []

    raw_entries = payload.get("entries")
    if not isinstance(raw_entries, list):
        return []

    rules: list[CorrectionRule] = []
    for item in raw_entries:
        if not isinstance(item, dict):
            continue
        source = normalize_whitespace(str(item.get("source", ""))).lower()
        target = normalize_whitespace(str(item.get("target", ""))).lower()
        if not source or not target or source == target:
            continue
        try:
            count = int(item.get("count", 0))
        except (TypeError, ValueError):
            continue
        if count < min_count:
            continue
        level = str(item.get("level", "phrase")).lower()
        if level not in {"token", "phrase"}:
            level = "phrase"
        rules.append(
            CorrectionRule(
                source=source,
                target=target,
                count=count,
                level=level,
                pattern=compile_correction_pattern(source),
            )
        )

    rules.sort(key=lambda rule: (-len(rule.source), -rule.count, rule.source))
    return rules


def preserve_replacement_case(original: str, replacement: str) -> str:
    if not original:
        return replacement
    if original.isupper():
        return replacement.upper()
    if original.islower():
        return replacement.lower()
    if original.istitle():
        return replacement.title()
    if original[0].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def apply_learned_corrections(
    sentences: list[str],
    correction_rules: list[CorrectionRule],
) -> dict[str, Any]:
    normalized_input = [normalize_whitespace(sentence) for sentence in sentences if normalize_whitespace(sentence)]
    if not normalized_input:
        return {
            "sentences": normalized_input,
            "status": "no_content",
            "rules_loaded": len(correction_rules),
            "rules_applied": 0,
            "replacement_count": 0,
            "apply_ratio": 0.0,
        }

    if not correction_rules:
        return {
            "sentences": normalized_input,
            "status": "no_rules",
            "rules_loaded": 0,
            "rules_applied": 0,
            "replacement_count": 0,
            "apply_ratio": 0.0,
        }

    corrected_sentences: list[str] = []
    applied_rule_keys: set[tuple[str, str]] = set()
    replacement_count = 0
    total_words = 0

    for sentence in normalized_input:
        text = sentence
        total_words += len(TOKEN_RE.findall(text))
        for rule in correction_rules:
            def replace_match(match: re.Match[str], target: str = rule.target) -> str:
                return preserve_replacement_case(match.group(0), target)

            text, hits = rule.pattern.subn(replace_match, text)
            if hits:
                replacement_count += hits
                applied_rule_keys.add((rule.source, rule.target))
        corrected_sentences.append(normalize_whitespace(text))

    apply_ratio = replacement_count / max(total_words, 1)

    if replacement_count > CORRECTION_MAX_REPLACEMENTS_PER_TRANSCRIPT:
        return {
            "sentences": normalized_input,
            "status": "skipped_max_replacements",
            "rules_loaded": len(correction_rules),
            "rules_applied": len(applied_rule_keys),
            "replacement_count": replacement_count,
            "apply_ratio": round(apply_ratio, 6),
        }

    if apply_ratio > CORRECTION_MAX_APPLY_RATIO:
        return {
            "sentences": normalized_input,
            "status": "skipped_high_ratio",
            "rules_loaded": len(correction_rules),
            "rules_applied": len(applied_rule_keys),
            "replacement_count": replacement_count,
            "apply_ratio": round(apply_ratio, 6),
        }

    status = "applied" if replacement_count > 0 else "no_matches"
    return {
        "sentences": corrected_sentences if replacement_count > 0 else normalized_input,
        "status": status,
        "rules_loaded": len(correction_rules),
        "rules_applied": len(applied_rule_keys),
        "replacement_count": replacement_count,
        "apply_ratio": round(apply_ratio, 6),
    }


def split_sentences(text: str) -> list[str]:
    candidates = SENTENCE_SPLIT_RE.split(normalize_whitespace(text))
    return [normalize_whitespace(item) for item in candidates if normalize_whitespace(item)]


def extract_clean_segments(whisper_result: dict) -> list[str]:
    cleaned: list[str] = []
    for segment in whisper_result.get("segments", []):
        text = normalize_whitespace(segment.get("text", ""))
        if text:
            cleaned.append(text)

    if not cleaned:
        fallback = normalize_whitespace(whisper_result.get("text", ""))
        if fallback:
            cleaned.append(fallback)

    return cleaned


def collect_sentences_from_segments(segments: list[str]) -> list[str]:
    sentences: list[str] = []
    for segment in segments:
        sentences.extend(split_sentences(segment))
    return sentences


def collapse_consecutive_duplicate_sentences(
    sentences: list[str], max_repeat: int, min_chars_to_collapse: int = LONG_SENTENCE_MIN_CHARS
) -> tuple[list[str], int]:
    if max_repeat < 1:
        return [], len(sentences)

    output: list[str] = []
    removed = 0
    previous = ""
    streak = 0

    for sentence in sentences:
        if sentence == previous:
            streak += 1
        else:
            previous = sentence
            streak = 1

        should_collapse = len(sentence) >= min_chars_to_collapse
        if not should_collapse or streak <= max_repeat:
            output.append(sentence)
        else:
            removed += 1

    return output, removed


def compute_repetition_metrics(sentences: list[str], segments_for_consecutive: list[str]) -> dict[str, Any]:
    normalized_sentences = [normalize_whitespace(item).lower() for item in sentences if normalize_whitespace(item)]
    normalized_segments = [normalize_whitespace(item).lower() for item in segments_for_consecutive if normalize_whitespace(item)]

    long_counter: Counter[str] = Counter(item for item in normalized_sentences if len(item) >= LONG_SENTENCE_MIN_CHARS)
    long_sentence_repeat_max = max(long_counter.values(), default=0)

    max_consecutive_identical_segments = 0
    previous = ""
    streak = 0
    for segment in normalized_segments:
        if len(segment) < LONG_SENTENCE_MIN_CHARS:
            previous = ""
            streak = 0
            continue
        if segment == previous:
            streak += 1
        else:
            previous = segment
            streak = 1
        max_consecutive_identical_segments = max(max_consecutive_identical_segments, streak)

    token_source = " ".join(normalized_sentences)
    tokens = TOKEN_RE.findall(token_source)

    if len(tokens) >= NGRAM_SIZE:
        grams = [" ".join(tokens[idx : idx + NGRAM_SIZE]) for idx in range(len(tokens) - NGRAM_SIZE + 1)]
        gram_counter: Counter[str] = Counter(grams)
        max_repeated_8gram_count = max(gram_counter.values(), default=0)
        repeated_instances = sum(count for count in gram_counter.values() if count > 1)
        repeated_8gram_ratio = repeated_instances / max(len(grams), 1)
    else:
        max_repeated_8gram_count = 0
        repeated_8gram_ratio = 0.0

    return {
        "sentence_count": len(normalized_sentences),
        "segment_count": len(normalized_segments),
        "long_sentence_repeat_max": int(long_sentence_repeat_max),
        "max_consecutive_identical_segments": int(max_consecutive_identical_segments),
        "max_repeated_8gram_count": int(max_repeated_8gram_count),
        "repeated_8gram_ratio": round(float(repeated_8gram_ratio), 6),
    }


def evaluate_quality(cleaned_segments: list[str]) -> dict[str, Any]:
    sentences = collect_sentences_from_segments(cleaned_segments)
    metrics_before = compute_repetition_metrics(sentences, cleaned_segments)

    normalized_sentences, removed_count = collapse_consecutive_duplicate_sentences(
        sentences, max_repeat=DELOOP_MAX_SENTENCE_REPEAT
    )
    total_before = len(sentences)
    removal_ratio = (removed_count / total_before) if total_before > 0 else 0.0
    normalization_applied = removed_count > 0

    metrics_after = compute_repetition_metrics(normalized_sentences, normalized_sentences)

    fail_reasons: list[str] = []
    if metrics_after["long_sentence_repeat_max"] >= LONG_SENTENCE_REPEAT_FAIL:
        fail_reasons.append(
            f"long_sentence_repeat_max={metrics_after['long_sentence_repeat_max']}>={LONG_SENTENCE_REPEAT_FAIL}"
        )
    if metrics_after["max_consecutive_identical_segments"] >= CONSECUTIVE_IDENTICAL_FAIL:
        fail_reasons.append(
            "max_consecutive_identical_segments="
            f"{metrics_after['max_consecutive_identical_segments']}>={CONSECUTIVE_IDENTICAL_FAIL}"
        )
    if metrics_after["max_repeated_8gram_count"] >= MAX_8GRAM_REPEAT_FAIL:
        fail_reasons.append(
            f"max_repeated_8gram_count={metrics_after['max_repeated_8gram_count']}>={MAX_8GRAM_REPEAT_FAIL}"
        )
    if metrics_after["repeated_8gram_ratio"] >= REPEATED_8GRAM_RATIO_FAIL:
        fail_reasons.append(
            f"repeated_8gram_ratio={metrics_after['repeated_8gram_ratio']:.4f}>={REPEATED_8GRAM_RATIO_FAIL}"
        )
    unstable_repetition_signal = (
        metrics_before["long_sentence_repeat_max"] >= max(4, LONG_SENTENCE_REPEAT_FAIL // 2)
        or metrics_before["max_consecutive_identical_segments"] >= (CONSECUTIVE_IDENTICAL_FAIL + 2)
        or metrics_before["max_repeated_8gram_count"] >= max(8, MAX_8GRAM_REPEAT_FAIL // 2)
        or metrics_before["repeated_8gram_ratio"] >= (REPEATED_8GRAM_RATIO_FAIL * 0.75)
    )
    if removal_ratio > DELOOP_MAX_REMOVAL_RATIO and unstable_repetition_signal:
        fail_reasons.append(
            f"normalization_removed_ratio={removal_ratio:.4f}>{DELOOP_MAX_REMOVAL_RATIO}"
        )

    quality_pass = len(fail_reasons) == 0

    return {
        "quality_pass": quality_pass,
        "fail_reasons": fail_reasons,
        "metrics_before": metrics_before,
        "metrics_after": metrics_after,
        "normalization_applied": normalization_applied,
        "normalization_removed_ratio": round(removal_ratio, 6),
        "normalized_sentences": normalized_sentences,
    }


def merge_chunk_sentence_lists(chunk_sentence_lists: list[list[str]]) -> list[str]:
    merged: list[str] = []
    for chunk_sentences in chunk_sentence_lists:
        if not chunk_sentences:
            continue
        overlap_limit = min(12, len(merged), len(chunk_sentences))
        drop_prefix = 0
        for size in range(overlap_limit, 0, -1):
            if merged[-size:] == chunk_sentences[:size]:
                drop_prefix = size
                break
        merged.extend(chunk_sentences[drop_prefix:])
    return merged


def identify_suspect_chunks(chunk_sentence_lists: list[list[str]]) -> list[int]:
    scores: list[tuple[float, int]] = []
    for idx, sentence_list in enumerate(chunk_sentence_lists):
        metrics = compute_repetition_metrics(sentence_list, sentence_list)
        score = 0.0
        score += max(metrics["long_sentence_repeat_max"] - 2, 0) * 5.0
        score += max(metrics["max_consecutive_identical_segments"] - 2, 0) * 4.0
        score += max(metrics["max_repeated_8gram_count"] - 6, 0) * 2.0
        score += max(metrics["repeated_8gram_ratio"] - 0.05, 0.0) * 100.0
        scores.append((score, idx))

    suspects = [idx for score, idx in scores if score > 0.0]
    if suspects:
        return sorted(set(suspects))

    if not scores:
        return []
    return [max(scores, key=lambda item: item[0])[1]]


def build_chunk_metas(audio_length_samples: int, sr: int) -> list[ChunkMeta]:
    chunk_samples = CHUNK_SECONDS * sr
    overlap_samples = CHUNK_OVERLAP_SECONDS * sr
    step_samples = max(chunk_samples - overlap_samples, 1)

    chunks: list[ChunkMeta] = []
    start = 0
    index = 0

    while start < audio_length_samples:
        end = min(start + chunk_samples, audio_length_samples)
        next_start = min(start + step_samples, audio_length_samples)
        unique_start_seconds = start / sr
        if end >= audio_length_samples:
            unique_end_seconds = audio_length_samples / sr
        else:
            unique_end_seconds = next_start / sr
        unique_duration_seconds = max(unique_end_seconds - unique_start_seconds, 0.0)

        chunks.append(
            ChunkMeta(
                index=index,
                start_sample=start,
                end_sample=end,
                unique_start_seconds=unique_start_seconds,
                unique_duration_seconds=unique_duration_seconds,
            )
        )

        if end >= audio_length_samples:
            break

        start = next_start
        index += 1

    return chunks


def run_whisper_decode(
    model: Any,
    audio_waveform: Any,
    language: str | None,
    decode_options: dict[str, Any],
    progress_callback: Callable[[float, float, float], None],
) -> dict:
    whisper_transcribe_module = importlib.import_module("whisper.transcribe")

    kwargs = {**decode_options}
    kwargs["language"] = language
    try:
        model_device = next(model.parameters()).device.type
    except (AttributeError, StopIteration):
        model_device = "cpu"
    kwargs["fp16"] = model_device == "cuda"

    with TqdmProgressPatch(progress_callback):
        return whisper_transcribe_module.transcribe(
            model,
            audio_waveform,
            verbose=None,
            **kwargs,
        )


def render_paragraphs_from_sentences(
    sentences: list[str], max_paragraph_chars: int = DEFAULT_MAX_PARAGRAPH_CHARS
) -> list[str]:
    normalized_sentences = [normalize_whitespace(item) for item in sentences if normalize_whitespace(item)]
    if not normalized_sentences:
        return []

    paragraphs: list[str] = []
    current: list[str] = []
    current_len = 0

    for sentence in normalized_sentences:
        sentence_len = len(sentence)
        projected = sentence_len if not current else current_len + 1 + sentence_len
        if current and projected > max_paragraph_chars:
            paragraphs.append(" ".join(current))
            current = [sentence]
            current_len = sentence_len
            continue
        current.append(sentence)
        current_len = projected

    if current:
        paragraphs.append(" ".join(current))

    return paragraphs


def build_language_meta(requested_language: str | None, detected_language: str | None) -> str:
    if requested_language is None:
        if detected_language:
            return f"{detected_language} (auto-detected)"
        return "unknown (auto-detected)"
    if detected_language and detected_language != requested_language:
        return f"{detected_language} (requested: {requested_language})"
    return requested_language


def build_markdown(
    source_name: str,
    now: datetime,
    model_name: str,
    requested_language: str | None,
    detected_language: str | None,
    paragraphs: list[str],
) -> str:
    lines = [
        "# Transcript",
        "",
        f"Source: {source_name}",
        f"Generated: {now.strftime('%Y-%m-%d')}",
        "Engine: openai-whisper",
        f"Model: {model_name}",
        f"Language: {build_language_meta(requested_language, detected_language)}",
        "",
        "## Transcript",
        "",
    ]

    if not paragraphs:
        lines.append("[No spoken content detected.]")
    else:
        for idx, paragraph in enumerate(paragraphs):
            lines.append(paragraph)
            if idx < len(paragraphs) - 1:
                lines.append("")

    return "\n".join(lines) + "\n"


def build_stage_plan(primary_model: str, allow_medium_fallback: bool) -> list[StageConfig]:
    stage_plan = [
        StageConfig(
            stage_id="L1",
            model_name=primary_model,
            mode="full",
            decode_options={
                "temperature": (0.0, 0.2, 0.4),
                "condition_on_previous_text": False,
                "beam_size": 5,
                "best_of": 5,
                "compression_ratio_threshold": 2.2,
                "logprob_threshold": -1.0,
                "no_speech_threshold": 0.6,
            },
        ),
        StageConfig(
            stage_id="L2",
            model_name=primary_model,
            mode="full",
            decode_options={
                "temperature": (0.2, 0.4, 0.6, 0.8),
                "condition_on_previous_text": False,
                "beam_size": None,
                "best_of": 5,
                "compression_ratio_threshold": 2.0,
                "logprob_threshold": -1.0,
                "no_speech_threshold": 0.6,
            },
        ),
        StageConfig(
            stage_id="L3",
            model_name=primary_model,
            mode="chunked",
            decode_options={
                "temperature": (0.2, 0.4, 0.6, 0.8),
                "condition_on_previous_text": False,
                "beam_size": None,
                "best_of": 5,
                "compression_ratio_threshold": 2.0,
                "logprob_threshold": -1.0,
                "no_speech_threshold": 0.6,
            },
        ),
        StageConfig(
            stage_id="L4",
            model_name=primary_model,
            mode="targeted",
            decode_options={
                "temperature": (0.4, 0.6, 0.8, 1.0),
                "condition_on_previous_text": False,
                "beam_size": None,
                "best_of": 5,
                "compression_ratio_threshold": 1.9,
                "logprob_threshold": -1.2,
                "no_speech_threshold": 0.6,
            },
        ),
    ]

    if allow_medium_fallback and not primary_model.lower().startswith("medium"):
        stage_plan.extend(
            [
                StageConfig(
                    stage_id="M1",
                    model_name="medium",
                    mode="full",
                    decode_options={
                        "temperature": (0.2, 0.4, 0.6, 0.8),
                        "condition_on_previous_text": False,
                        "beam_size": None,
                        "best_of": 5,
                        "compression_ratio_threshold": 2.0,
                        "logprob_threshold": -1.0,
                        "no_speech_threshold": 0.6,
                    },
                ),
                StageConfig(
                    stage_id="M2",
                    model_name="medium",
                    mode="chunked",
                    decode_options={
                        "temperature": (0.4, 0.6, 0.8, 1.0),
                        "condition_on_previous_text": False,
                        "beam_size": None,
                        "best_of": 5,
                        "compression_ratio_threshold": 1.9,
                        "logprob_threshold": -1.2,
                        "no_speech_threshold": 0.6,
                    },
                ),
            ]
        )

    return stage_plan


def run_full_stage(
    stage: StageConfig,
    audio_waveform: Any,
    audio_duration_seconds: float,
    language: str | None,
    model_store: ModelStore,
    prior_speed_x: float,
    prior_source: str,
) -> StageAttempt:
    progress = AdaptiveProgress(
        label=f"transcribing:{stage.stage_id}",
        total_audio_seconds=audio_duration_seconds,
        prior_speed_x=prior_speed_x,
        prior_source=prior_source,
    )

    def on_progress(n: float, total: float, _elapsed: float) -> None:
        if total <= 0:
            return
        progress.update(audio_duration_seconds * (n / total))

    model = model_store.get(stage.model_name)
    result = run_whisper_decode(model, audio_waveform, language, stage.decode_options, on_progress)
    final_speed_x = progress.finish()

    cleaned_segments = extract_clean_segments(result)
    quality = evaluate_quality(cleaned_segments)

    return StageAttempt(
        stage_id=stage.stage_id,
        model_name=stage.model_name,
        mode=stage.mode,
        detected_language=result.get("language"),
        normalized_sentences=quality["normalized_sentences"],
        quality_metrics_before=quality["metrics_before"],
        quality_metrics_after=quality["metrics_after"],
        quality_pass=quality["quality_pass"],
        fail_reasons=quality["fail_reasons"],
        normalization_applied=quality["normalization_applied"],
        normalization_removed_ratio=quality["normalization_removed_ratio"],
        final_speed_x=final_speed_x,
        eta_prior_source=prior_source,
        eta_prior_speed_x=prior_speed_x,
    )


def run_chunked_stage(
    stage: StageConfig,
    audio_waveform: Any,
    sr: int,
    audio_duration_seconds: float,
    language: str | None,
    model_store: ModelStore,
    prior_speed_x: float,
    prior_source: str,
    existing_chunks: list[list[str]] | None = None,
    targeted_indices: list[int] | None = None,
) -> StageAttempt:
    chunk_metas = build_chunk_metas(len(audio_waveform), sr)
    if not chunk_metas:
        raise RuntimeError("Unable to compute chunk metadata for chunked decode.")

    if existing_chunks is None:
        chunk_sentence_lists: list[list[str]] = [[] for _ in chunk_metas]
    else:
        chunk_sentence_lists = [list(item) for item in existing_chunks]
        if len(chunk_sentence_lists) != len(chunk_metas):
            chunk_sentence_lists = [[] for _ in chunk_metas]

    progress = AdaptiveProgress(
        label=f"transcribing:{stage.stage_id}",
        total_audio_seconds=audio_duration_seconds,
        prior_speed_x=prior_speed_x,
        prior_source=prior_source,
    )

    model = model_store.get(stage.model_name)

    for chunk in chunk_metas:
        should_decode = targeted_indices is None or chunk.index in targeted_indices
        if not should_decode and chunk_sentence_lists[chunk.index]:
            progress.update(chunk.unique_start_seconds + chunk.unique_duration_seconds)
            continue

        chunk_audio = audio_waveform[chunk.start_sample : chunk.end_sample]

        def on_progress(n: float, total: float, _elapsed: float, chunk_info: ChunkMeta = chunk) -> None:
            if total <= 0:
                return
            ratio = n / total
            processed = chunk_info.unique_start_seconds + chunk_info.unique_duration_seconds * ratio
            progress.update(processed)

        result = run_whisper_decode(model, chunk_audio, language, stage.decode_options, on_progress)
        cleaned_segments = extract_clean_segments(result)
        chunk_sentence_lists[chunk.index] = collect_sentences_from_segments(cleaned_segments)
        progress.update(chunk.unique_start_seconds + chunk.unique_duration_seconds)

    final_speed_x = progress.finish()

    merged_sentences = merge_chunk_sentence_lists(chunk_sentence_lists)
    quality = evaluate_quality(merged_sentences)

    return StageAttempt(
        stage_id=stage.stage_id,
        model_name=stage.model_name,
        mode=stage.mode,
        detected_language=language,
        normalized_sentences=quality["normalized_sentences"],
        quality_metrics_before=quality["metrics_before"],
        quality_metrics_after=quality["metrics_after"],
        quality_pass=quality["quality_pass"],
        fail_reasons=quality["fail_reasons"],
        normalization_applied=quality["normalization_applied"],
        normalization_removed_ratio=quality["normalization_removed_ratio"],
        final_speed_x=final_speed_x,
        eta_prior_source=prior_source,
        eta_prior_speed_x=prior_speed_x,
        chunk_sentence_lists=chunk_sentence_lists,
        suspect_chunk_indices=identify_suspect_chunks(chunk_sentence_lists),
    )


def format_metrics(metrics: dict[str, Any]) -> str:
    return json.dumps(metrics, sort_keys=True, separators=(",", ":"))


def run_stage_ladder(
    audio_waveform: Any,
    sr: int,
    audio_duration_seconds: float,
    language: str | None,
    primary_model: str,
    allow_medium_fallback: bool,
    device: str,
    runtime_name: str | None,
    run_log_handle: TextIO | None,
) -> tuple[StageAttempt, list[dict[str, Any]]]:
    model_store = ModelStore(device)
    stage_plan = build_stage_plan(primary_model, allow_medium_fallback)
    stage_history: list[dict[str, Any]] = []
    latest_chunk_attempt: StageAttempt | None = None

    for stage in stage_plan:
        prior_speed_x, prior_source = get_historical_speed_prior(stage.model_name, runtime_name)
        write_event(
            run_log_handle,
            (
                f"decode_stage_start={stage.stage_id} model={stage.model_name} mode={stage.mode} "
                f"eta_prior_source={prior_source} eta_prior_speed_x={prior_speed_x:.3f}"
            ),
        )

        if stage.mode == "full":
            attempt = run_full_stage(
                stage=stage,
                audio_waveform=audio_waveform,
                audio_duration_seconds=audio_duration_seconds,
                language=language,
                model_store=model_store,
                prior_speed_x=prior_speed_x,
                prior_source=prior_source,
            )
        elif stage.mode == "chunked":
            attempt = run_chunked_stage(
                stage=stage,
                audio_waveform=audio_waveform,
                sr=sr,
                audio_duration_seconds=audio_duration_seconds,
                language=language,
                model_store=model_store,
                prior_speed_x=prior_speed_x,
                prior_source=prior_source,
            )
            latest_chunk_attempt = attempt
        elif stage.mode == "targeted":
            if latest_chunk_attempt is None or not latest_chunk_attempt.chunk_sentence_lists:
                attempt = run_chunked_stage(
                    stage=stage,
                    audio_waveform=audio_waveform,
                    sr=sr,
                    audio_duration_seconds=audio_duration_seconds,
                    language=language,
                    model_store=model_store,
                    prior_speed_x=prior_speed_x,
                    prior_source=prior_source,
                )
            else:
                targeted_indices = latest_chunk_attempt.suspect_chunk_indices or []
                if not targeted_indices:
                    targeted_indices = [0]
                write_event(run_log_handle, f"decode_stage_targeted_indices={targeted_indices}")
                attempt = run_chunked_stage(
                    stage=stage,
                    audio_waveform=audio_waveform,
                    sr=sr,
                    audio_duration_seconds=audio_duration_seconds,
                    language=language,
                    model_store=model_store,
                    prior_speed_x=prior_speed_x,
                    prior_source=prior_source,
                    existing_chunks=latest_chunk_attempt.chunk_sentence_lists,
                    targeted_indices=targeted_indices,
                )
                latest_chunk_attempt = attempt
        else:
            raise RuntimeError(f"Unsupported decode stage mode: {stage.mode}")

        stage_record = {
            "stage_id": attempt.stage_id,
            "model_name": attempt.model_name,
            "mode": attempt.mode,
            "quality_pass": attempt.quality_pass,
            "fail_reasons": list(attempt.fail_reasons),
            "metrics_before": attempt.quality_metrics_before,
            "metrics_after": attempt.quality_metrics_after,
            "normalization_applied": attempt.normalization_applied,
            "normalization_removed_ratio": attempt.normalization_removed_ratio,
            "final_speed_x": round(attempt.final_speed_x, 6),
            "eta_prior_source": attempt.eta_prior_source,
            "eta_prior_speed_x": round(attempt.eta_prior_speed_x, 6),
        }
        stage_history.append(stage_record)

        write_event(
            run_log_handle,
            (
                f"decode_stage_end={attempt.stage_id} quality_gate={'pass' if attempt.quality_pass else 'fail'} "
                f"normalization_applied={str(attempt.normalization_applied).lower()} "
                f"normalization_removed_ratio={attempt.normalization_removed_ratio:.4f} "
                f"final_speed_x={attempt.final_speed_x:.3f}"
            ),
        )
        write_event(run_log_handle, f"decode_stage_metrics_before={format_metrics(attempt.quality_metrics_before)}")
        write_event(run_log_handle, f"decode_stage_metrics_after={format_metrics(attempt.quality_metrics_after)}")
        if attempt.fail_reasons:
            write_event(run_log_handle, f"decode_stage_fail_reasons={attempt.fail_reasons}")

        if attempt.quality_pass:
            return attempt, stage_history

    failure_summary = [
        f"{item['stage_id']}:{','.join(item['fail_reasons']) if item['fail_reasons'] else 'quality_fail'}"
        for item in stage_history
    ]
    raise RuntimeError("quality_gate_failed_repetition; stages_exhausted=" + " | ".join(failure_summary))


def process_single_file(
    input_path: Path,
    keep_intermediates: bool,
    whisper_model: str,
    language: str | None,
    allow_medium_fallback: bool,
    correction_rules: list[CorrectionRule],
    device: str,
    runtime_name: str | None,
    run_log_handle: TextIO | None,
) -> dict[str, Any]:
    now = datetime.now()
    transcript_target = build_transcript_path(input_path, now)
    archive_target = build_archive_path(input_path)

    log(f"input={input_path}")
    log(f"transcript_path={transcript_target}")
    log(f"archive_path={archive_target}")
    log(f"whisper_model={whisper_model}")
    log(f"language={'auto' if language is None else language}")
    log(f"allow_medium_fallback={allow_medium_fallback}")
    log(f"correction_rules_loaded={len(correction_rules)}")

    if keep_intermediates:
        run_id = now.strftime("%Y%m%d_%H%M%S")
        temp_dir = unique_path(WORK_DIR / f"{run_id}_{sanitize_windows_name(input_path.stem)}")
        temp_dir.mkdir(parents=True, exist_ok=False)
        cleanup_temp_dir = False
    else:
        temp_dir = Path(tempfile.mkdtemp(prefix="transcribe_", dir=str(WORK_DIR)))
        cleanup_temp_dir = True

    wav_path = temp_dir / "audio_16k.wav"
    transcript_temp_path = temp_dir / "transcript.md"
    wrote_transcript = False
    detected_language: str | None = None
    audio_duration_seconds: float | None = None
    stage_attempt: StageAttempt | None = None
    correction_result: dict[str, Any] = {
        "sentences": [],
        "status": "not_run",
        "rules_loaded": len(correction_rules),
        "rules_applied": 0,
        "replacement_count": 0,
        "apply_ratio": 0.0,
    }
    stage_history: list[dict[str, Any]] = []
    started = perf_counter()

    try:
        write_event(run_log_handle, "step=convert_to_wav start")
        run_ffmpeg_to_wav(input_path, wav_path)
        write_event(run_log_handle, "step=convert_to_wav done")

        audio_duration_seconds = get_audio_duration_seconds(wav_path)
        if audio_duration_seconds is None:
            raise RuntimeError("Unable to read converted wav duration.")
        write_event(run_log_handle, f"audio_duration={format_duration(audio_duration_seconds)}")

        audio_waveform, sr = load_audio_from_wav(wav_path)

        write_event(run_log_handle, "step=transcribe start")
        stage_attempt, stage_history = run_stage_ladder(
            audio_waveform=audio_waveform,
            sr=sr,
            audio_duration_seconds=audio_duration_seconds,
            language=language,
            primary_model=whisper_model,
            allow_medium_fallback=allow_medium_fallback,
            device=device,
            runtime_name=runtime_name,
            run_log_handle=run_log_handle,
        )
        write_event(run_log_handle, "step=transcribe done")

        detected_language = stage_attempt.detected_language
        correction_result = apply_learned_corrections(stage_attempt.normalized_sentences, correction_rules)
        write_event(
            run_log_handle,
            (
                f"correction_apply_status={correction_result['status']} "
                f"correction_rules_loaded={correction_result['rules_loaded']} "
                f"correction_rules_applied={correction_result['rules_applied']} "
                f"correction_replacements={correction_result['replacement_count']} "
                f"correction_apply_ratio={correction_result['apply_ratio']:.6f}"
            ),
        )
        if str(correction_result["status"]).startswith("skipped_"):
            write_event(
                run_log_handle,
                (
                    f"correction_warning=status={correction_result['status']} "
                    "original_transcript_text_used=true"
                ),
            )

        sentences_for_render = correction_result["sentences"]
        paragraphs = render_paragraphs_from_sentences(sentences_for_render)

        write_event(run_log_handle, "step=render_transcript start")
        markdown = build_markdown(
            source_name=input_path.name,
            now=now,
            model_name=stage_attempt.model_name,
            requested_language=language,
            detected_language=detected_language,
            paragraphs=paragraphs,
        )
        write_event(run_log_handle, "step=render_transcript done")

        write_event(run_log_handle, "step=write_transcript start")
        transcript_temp_path.write_text(markdown, encoding="utf-8")
        shutil.move(str(transcript_temp_path), str(transcript_target))
        wrote_transcript = True

        write_event(run_log_handle, "step=archive_source start")
        shutil.move(str(input_path), str(archive_target))
        write_event(run_log_handle, "step=archive_source done")
    except Exception as exc:
        if wrote_transcript and transcript_target.exists():
            transcript_target.unlink()
        raise PipelineError(
            input_path=input_path,
            transcript_target=transcript_target,
            archive_target=archive_target,
            message=f"Pipeline failed for {input_path.name}: {exc}",
        ) from exc
    finally:
        if cleanup_temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
            log("cleanup=done")
        else:
            log(f"cleanup=skipped keep_intermediates=true intermediates_dir={temp_dir}")

    elapsed = perf_counter() - started
    log("status=success")

    assert stage_attempt is not None
    return {
        "input_path": input_path,
        "transcript_path": transcript_target,
        "archive_path": archive_target,
        "detected_language": detected_language,
        "audio_duration_seconds": audio_duration_seconds,
        "duration_seconds": elapsed,
        "decode_stage": stage_attempt.stage_id,
        "stage_model": stage_attempt.model_name,
        "quality_pass": stage_attempt.quality_pass,
        "quality_metrics_before": stage_attempt.quality_metrics_before,
        "quality_metrics_after": stage_attempt.quality_metrics_after,
        "normalization_applied": stage_attempt.normalization_applied,
        "normalization_removed_ratio": stage_attempt.normalization_removed_ratio,
        "final_speed_x": stage_attempt.final_speed_x,
        "eta_prior_source": stage_attempt.eta_prior_source,
        "eta_prior_speed_x": stage_attempt.eta_prior_speed_x,
        "fallback_model_used": stage_attempt.model_name != whisper_model,
        "correction_rules_loaded": correction_result["rules_loaded"],
        "correction_rules_applied": correction_result["rules_applied"],
        "correction_replacements": correction_result["replacement_count"],
        "correction_apply_ratio": correction_result["apply_ratio"],
        "correction_apply_status": correction_result["status"],
        "stage_history": stage_history,
    }


def write_batch_report(
    run_started_at: datetime,
    run_id: str,
    args: argparse.Namespace,
    device: str,
    runtime_name: str | None,
    results: list[dict[str, Any]],
    successes: int,
    failures: int,
    retries: int,
    exit_code: int,
) -> Path:
    report_path = unique_path(RUNS_DIR / f"{run_started_at.strftime('%Y%m%d_%H%M%S')}_batch_report.md")
    lines = [
        "# Batch Transcription Report",
        "",
        f"- Run ID: `{run_id}`",
        f"- Generated: `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
        f"- Device: `{device}`",
        f"- Runtime: `{runtime_name or 'unknown'}`",
        f"- Model: `{args.whisper_model}`",
        f"- Language: `{args.language or 'auto'}`",
        f"- Allow Medium Fallback: `{args.allow_medium_fallback}`",
        f"- Keep Intermediates: `{args.keep_intermediates}`",
        f"- Command: `{subprocess.list2cmdline(sys.argv)}`",
        "",
        "## Summary",
        "",
        f"- Total files: `{len(results)}`",
        f"- Successes: `{successes}`",
        f"- Failures: `{failures}`",
        f"- Retries: `{retries}`",
        f"- Exit code: `{exit_code}`",
        "",
        "## Per-file Results",
        "",
        "| Input | Status | Attempts | Stage | Transcript | Archive | Language | Speed (x) | Quality | Corrections | Error |",
        "| --- | --- | ---: | --- | --- | --- | --- | ---: | --- | --- | --- |",
    ]

    for item in results:
        transcript_cell = to_display_path(item["transcript_path"]) if item.get("transcript_path") else "-"
        archive_cell = to_display_path(item["archive_path"]) if item.get("archive_path") else "-"
        error_text = normalize_whitespace(item.get("error", ""))
        if len(error_text) > 180:
            error_text = error_text[:177] + "..."
        lines.append(
            "| "
            + " | ".join(
                [
                    to_display_path(item["input_path"]),
                    item["status"],
                    str(item.get("attempts", 0)),
                    str(item.get("decode_stage", "-")),
                    transcript_cell,
                    archive_cell,
                    str(item.get("detected_language") or "-"),
                    f"{item.get('final_speed_x', 0.0):.2f}",
                    "pass" if item.get("quality_pass") else "fail",
                    (
                        f"{item.get('correction_apply_status', 'not_run')}:"
                        f"{item.get('correction_rules_applied', 0)}"
                    ),
                    error_text or "-",
                ]
            )
            + " |"
        )

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Transcribe recordings from recordings/current using CUDA or CPU. "
            "With --input, process one file; otherwise process all supported files."
        )
    )
    parser.add_argument(
        "--input",
        default=None,
        help="Input audio path inside recordings/current (example: recordings/current/example.mp3).",
    )
    parser.add_argument(
        "--keep-intermediates",
        action="store_true",
        help="Keep generated wav/temp files for debugging.",
    )
    parser.add_argument(
        "--whisper-model",
        default="medium",
        help="Whisper model name to use (default: medium).",
    )
    parser.add_argument(
        "--language",
        default="en",
        help="Language code (default: en). Use 'auto' to enable auto-detect.",
    )
    parser.add_argument(
        "--device",
        choices=("auto", "cuda", "cpu"),
        default="auto",
        help="Inference device (default: auto; CUDA when available, otherwise CPU).",
    )
    parser.add_argument(
        "--allow-medium-fallback",
        action="store_true",
        help="Emergency-only: allow medium fallback after all primary-model recovery stages fail.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if isinstance(args.language, str) and args.language.lower() == "auto":
        args.language = None
    ensure_directories()
    correction_rules = load_correction_rules()

    run_started_at = datetime.now()
    run_started_perf = perf_counter()
    run_id = run_started_at.strftime("%Y%m%d_%H%M%S_%f")
    mode = "auto"
    selected_device = "unknown"
    runtime_name: str | None = None
    retries = 0
    successes = 0
    failures = 0
    results: list[dict[str, Any]] = []
    report_path: Path | None = None
    exit_code = 1
    planned_total_files = 0

    with RUN_HISTORY_LOG.open("a", encoding="utf-8") as run_log_handle:
        write_run_log_line(run_log_handle, "")
        write_run_log_line(run_log_handle, "=" * 80)
        write_run_log_line(run_log_handle, f"run_id={run_id}")
        write_run_log_line(run_log_handle, f"started_at={run_started_at.isoformat(timespec='seconds')}")
        write_run_log_line(run_log_handle, f"tool_version={TOOL_VERSION}")
        write_run_log_line(run_log_handle, f"command={subprocess.list2cmdline(sys.argv)}")
        write_run_log_line(run_log_handle, f"python={platform.python_version()}")
        write_run_log_line(run_log_handle, f"python_executable={sys.executable}")

        try:
            if args.input:
                input_paths = [resolve_input_path(args.input)]
            else:
                input_paths = discover_current_inputs()
                if not input_paths:
                    raise FileNotFoundError(
                        "No supported audio files found in recordings/current. "
                        f"Supported extensions: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
                    )

            mode = "single" if len(input_paths) == 1 else "batch"
            planned_total_files = len(input_paths)
            write_run_log_line(run_log_handle, f"mode={mode}")
            write_run_log_line(run_log_handle, f"files={len(input_paths)}")
            for index, input_path in enumerate(input_paths, start=1):
                write_run_log_line(run_log_handle, f"file_{index}={to_display_path(input_path)}")

            selected_device, runtime_name = require_runtime(args.device)
            log(f"device={selected_device} runtime={runtime_name}")
            write_run_log_line(run_log_handle, f"device={selected_device}")
            write_run_log_line(run_log_handle, f"runtime={runtime_name}")
            write_run_log_line(run_log_handle, f"whisper_model={args.whisper_model}")
            write_run_log_line(run_log_handle, f"language={'auto' if args.language is None else args.language}")
            write_run_log_line(run_log_handle, f"allow_medium_fallback={args.allow_medium_fallback}")
            write_run_log_line(run_log_handle, f"keep_intermediates={args.keep_intermediates}")
            write_run_log_line(run_log_handle, f"correction_rules_loaded={len(correction_rules)}")
            if args.allow_medium_fallback and args.whisper_model.lower().startswith("medium"):
                write_run_log_line(
                    run_log_handle,
                    "allow_medium_fallback_ignored=true reason=primary_model_is_medium",
                )
                log("allow_medium_fallback=ignored primary_model_is_medium")

            for input_path in input_paths:
                attempt = 0
                while attempt < 2:
                    attempt += 1
                    attempt_started = perf_counter()
                    write_run_log_line(
                        run_log_handle,
                        f"attempt_start input={to_display_path(input_path)} attempt={attempt}",
                    )
                    log(f"file_start={input_path.name} attempt={attempt}")

                    try:
                        processed = process_single_file(
                            input_path=input_path,
                            keep_intermediates=args.keep_intermediates,
                            whisper_model=args.whisper_model,
                            language=args.language,
                            allow_medium_fallback=args.allow_medium_fallback,
                            correction_rules=correction_rules,
                            device=selected_device,
                            runtime_name=runtime_name,
                            run_log_handle=run_log_handle,
                        )
                        duration = perf_counter() - attempt_started
                        successes += 1
                        result_record = {
                            "input_path": processed["input_path"],
                            "status": "success",
                            "attempts": attempt,
                            "transcript_path": processed["transcript_path"],
                            "archive_path": processed["archive_path"],
                            "detected_language": processed.get("detected_language"),
                            "audio_duration_seconds": processed.get("audio_duration_seconds"),
                            "duration_seconds": duration,
                            "decode_stage": processed.get("decode_stage"),
                            "quality_pass": processed.get("quality_pass"),
                            "normalization_applied": processed.get("normalization_applied"),
                            "normalization_removed_ratio": processed.get("normalization_removed_ratio"),
                            "final_speed_x": processed.get("final_speed_x"),
                            "fallback_model_used": processed.get("fallback_model_used"),
                            "correction_rules_loaded": processed.get("correction_rules_loaded", 0),
                            "correction_rules_applied": processed.get("correction_rules_applied", 0),
                            "correction_replacements": processed.get("correction_replacements", 0),
                            "correction_apply_ratio": processed.get("correction_apply_ratio", 0.0),
                            "correction_apply_status": processed.get("correction_apply_status", "not_run"),
                            "error": "",
                        }
                        results.append(result_record)

                        write_run_log_line(
                            run_log_handle,
                            (
                                "attempt_end "
                                f"input={to_display_path(input_path)} "
                                f"attempt={attempt} status=success "
                                f"duration_seconds={duration:.3f} "
                                f"transcript_path={to_display_path(processed['transcript_path'])} "
                                f"archive_path={to_display_path(processed['archive_path'])} "
                                f"detected_language={processed.get('detected_language') or '-'} "
                                f"audio_duration_seconds={processed.get('audio_duration_seconds') or '-'} "
                                f"decode_stage={processed.get('decode_stage')} "
                                f"quality_gate={'pass' if processed.get('quality_pass') else 'fail'} "
                                f"normalization_applied={str(processed.get('normalization_applied')).lower()} "
                                f"normalization_removed_ratio={processed.get('normalization_removed_ratio', 0.0):.4f} "
                                f"final_speed_x={processed.get('final_speed_x', 0.0):.3f} "
                                f"eta_prior_source={processed.get('eta_prior_source')} "
                                f"eta_prior_speed_x={processed.get('eta_prior_speed_x', 0.0):.3f} "
                                f"fallback_model_used={str(processed.get('fallback_model_used')).lower()} "
                                f"correction_rules_loaded={processed.get('correction_rules_loaded', 0)} "
                                f"correction_rules_applied={processed.get('correction_rules_applied', 0)} "
                                f"correction_replacements={processed.get('correction_replacements', 0)} "
                                f"correction_apply_ratio={processed.get('correction_apply_ratio', 0.0):.6f} "
                                f"correction_apply_status={processed.get('correction_apply_status', 'not_run')}"
                            ),
                        )
                        write_run_log_line(
                            run_log_handle,
                            f"attempt_quality_metrics_before={format_metrics(processed.get('quality_metrics_before', {}))}",
                        )
                        write_run_log_line(
                            run_log_handle,
                            f"attempt_quality_metrics_after={format_metrics(processed.get('quality_metrics_after', {}))}",
                        )
                        log(f"file_done=success input={input_path.name}")
                        break
                    except PipelineError as exc:
                        duration = perf_counter() - attempt_started
                        error_text = str(exc)
                        trace_text = traceback.format_exc()
                        write_run_log_line(
                            run_log_handle,
                            (
                                "attempt_end "
                                f"input={to_display_path(input_path)} "
                                f"attempt={attempt} status=failed "
                                f"duration_seconds={duration:.3f} "
                                f"transcript_path={to_display_path(exc.transcript_target)} "
                                f"archive_path={to_display_path(exc.archive_target)} "
                                f"error={normalize_whitespace(error_text)}"
                            ),
                        )
                        write_run_log_multiline(run_log_handle, "traceback ", trace_text)
                        if attempt < 2:
                            retries += 1
                            log(f"retry=scheduled input={input_path.name} next_attempt={attempt + 1}")
                            write_run_log_line(
                                run_log_handle,
                                f"retry_scheduled input={to_display_path(input_path)} next_attempt={attempt + 1}",
                            )
                            continue

                        failures += 1
                        results.append(
                            {
                                "input_path": exc.input_path,
                                "status": "failed",
                                "attempts": attempt,
                                "transcript_path": exc.transcript_target,
                                "archive_path": exc.archive_target,
                                "detected_language": None,
                                "duration_seconds": duration,
                                "decode_stage": "-",
                                "quality_pass": False,
                                "normalization_applied": False,
                                "normalization_removed_ratio": 0.0,
                                "final_speed_x": 0.0,
                                "fallback_model_used": False,
                                "correction_rules_loaded": len(correction_rules),
                                "correction_rules_applied": 0,
                                "correction_replacements": 0,
                                "correction_apply_ratio": 0.0,
                                "correction_apply_status": "not_run",
                                "error": error_text,
                            }
                        )
                        print(f"ERROR: {error_text}", file=sys.stderr)
                        log(f"file_done=failed input={input_path.name}")
                        break

            if mode == "batch":
                exit_code = 0 if failures == 0 else (2 if successes > 0 else 1)
                report_path = write_batch_report(
                    run_started_at=run_started_at,
                    run_id=run_id,
                    args=args,
                    device=selected_device,
                    runtime_name=runtime_name,
                    results=results,
                    successes=successes,
                    failures=failures,
                    retries=retries,
                    exit_code=exit_code,
                )
                log(f"batch_report={report_path}")
                write_run_log_line(run_log_handle, f"batch_report={to_display_path(report_path)}")
            else:
                exit_code = 0 if failures == 0 else 1

        except Exception as exc:
            failures = max(failures, 1)
            exit_code = 1
            error_text = f"fatal_error={exc}"
            write_run_log_line(run_log_handle, error_text)
            write_run_log_multiline(run_log_handle, "traceback ", traceback.format_exc())
            print(f"ERROR: {exc}", file=sys.stderr)
        finally:
            total_duration = perf_counter() - run_started_perf
            speeds = [item.get("final_speed_x", 0.0) for item in results if item.get("final_speed_x", 0.0) > 0]
            avg_speed = statistics.mean(speeds) if speeds else 0.0
            write_run_log_line(run_log_handle, f"summary.mode={mode}")
            write_run_log_line(run_log_handle, f"summary.total_files={planned_total_files}")
            write_run_log_line(run_log_handle, f"summary.successes={successes}")
            write_run_log_line(run_log_handle, f"summary.failures={failures}")
            write_run_log_line(run_log_handle, f"summary.retries={retries}")
            write_run_log_line(run_log_handle, f"summary.duration_seconds={total_duration:.3f}")
            write_run_log_line(run_log_handle, f"summary.final_speed_x={avg_speed:.3f}")
            write_run_log_line(run_log_handle, f"summary.exit_code={exit_code}")
            if report_path is not None:
                write_run_log_line(run_log_handle, f"summary.report={to_display_path(report_path)}")
            write_run_log_line(run_log_handle, f"ended_at={datetime.now().isoformat(timespec='seconds')}")
            write_run_log_line(run_log_handle, "=" * 80)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
