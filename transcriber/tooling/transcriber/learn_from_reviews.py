import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

TOKEN_RE = re.compile(r"[a-z0-9']+")
WHITESPACE_RE = re.compile(r"\s+")

SCRIPT_DIR = Path(__file__).resolve().parent
if SCRIPT_DIR.name == "transcriber" and SCRIPT_DIR.parent.name == "tooling":
    ROOT_DIR = SCRIPT_DIR.parent.parent
else:
    ROOT_DIR = SCRIPT_DIR

TOOLING_DIR = ROOT_DIR / "tooling" / "transcriber"
CORRECTIONS_DIR = TOOLING_DIR / "corrections"
CORRECTION_MEMORY_PATH = CORRECTIONS_DIR / "correction_memory.json"
INGESTED_PAIRS_PATH = CORRECTIONS_DIR / "ingested_pairs.json"
DOCS_DIR = ROOT_DIR / "docs"
RUN_HISTORY_LOG = DOCS_DIR / "run_history.log"
REVIEWS_RAW_DIR = ROOT_DIR / "reviews" / "raw"
REVIEWS_FINAL_DIR = ROOT_DIR / "reviews" / "final"


def log(message: str) -> None:
    print(message, flush=True)


def normalize_whitespace(text: str) -> str:
    return WHITESPACE_RE.sub(" ", text).strip()


def ensure_directories() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    CORRECTIONS_DIR.mkdir(parents=True, exist_ok=True)
    REVIEWS_RAW_DIR.mkdir(parents=True, exist_ok=True)
    REVIEWS_FINAL_DIR.mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            return payload
    except Exception:
        pass
    return dict(default)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def extract_transcript_body(markdown_text: str) -> str:
    marker = "## Transcript"
    if marker not in markdown_text:
        return ""
    _, tail = markdown_text.split(marker, 1)
    return normalize_whitespace(tail)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_safe_phrase(value: str) -> bool:
    value = normalize_whitespace(value)
    if len(value) < 3:
        return False
    collapsed = value.replace(" ", "")
    if not collapsed:
        return False
    if collapsed.isdigit():
        return False
    if not re.search(r"[a-z]", value):
        return False
    if re.fullmatch(r"[^a-z0-9']+", value):
        return False
    return True


def collect_replacement_candidates(raw_body: str, final_body: str) -> Counter[tuple[str, str, str]]:
    raw_tokens = TOKEN_RE.findall(raw_body.lower())
    final_tokens = TOKEN_RE.findall(final_body.lower())
    matcher = SequenceMatcher(a=raw_tokens, b=final_tokens, autojunk=False)
    replacements: Counter[tuple[str, str, str]] = Counter()

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag != "replace":
            continue
        src_tokens = raw_tokens[i1:i2]
        dst_tokens = final_tokens[j1:j2]
        if not src_tokens or not dst_tokens:
            continue

        source = normalize_whitespace(" ".join(src_tokens))
        target = normalize_whitespace(" ".join(dst_tokens))
        if not source or not target or source == target:
            continue
        if not is_safe_phrase(source) or not is_safe_phrase(target):
            continue

        level = "token" if len(src_tokens) == 1 and len(dst_tokens) == 1 else "phrase"
        replacements[(source, target, level)] += 1

    return replacements


def write_run_history(lines: list[str]) -> None:
    with RUN_HISTORY_LOG.open("a", encoding="utf-8") as handle:
        handle.write("\n")
        handle.write("=" * 80 + "\n")
        for line in lines:
            handle.write(line.rstrip() + "\n")
        handle.write("=" * 80 + "\n")
        handle.flush()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Ingest reviewed transcript pairs from reviews/raw and reviews/final "
            "to build correction memory."
        )
    )
    parser.add_argument(
        "--min-occurrences",
        type=int,
        default=2,
        help="Minimum replacement occurrences required to keep a correction rule (default: 2).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    ensure_directories()

    now = datetime.now()
    run_id = now.strftime("%Y%m%d_%H%M%S_%f")
    now_iso = now.isoformat(timespec="seconds")

    memory = load_json(
        CORRECTION_MEMORY_PATH,
        {"version": 1, "updated_at": None, "entries": []},
    )
    ingested = load_json(
        INGESTED_PAIRS_PATH,
        {"version": 1, "updated_at": None, "pairs": []},
    )

    memory_entries = memory.get("entries")
    if not isinstance(memory_entries, list):
        memory_entries = []
    ingested_pairs = ingested.get("pairs")
    if not isinstance(ingested_pairs, list):
        ingested_pairs = []

    existing_ingested_keys: set[tuple[str, str, str]] = set()
    cleaned_pairs: list[dict[str, Any]] = []
    for item in ingested_pairs:
        if not isinstance(item, dict):
            continue
        raw_file = str(item.get("raw_file", ""))
        final_file = str(item.get("final_file", ""))
        final_hash = str(item.get("final_hash", ""))
        if not raw_file or not final_file or not final_hash:
            continue
        key = (raw_file, final_file, final_hash)
        if key in existing_ingested_keys:
            continue
        existing_ingested_keys.add(key)
        cleaned_pairs.append(
            {
                "raw_file": raw_file,
                "final_file": final_file,
                "final_hash": final_hash,
                "ingested_at": str(item.get("ingested_at", now_iso)),
            }
        )

    files_scanned = 0
    pairs_ingested = 0
    skipped_missing_final = 0
    skipped_already_ingested = 0
    skipped_missing_body = 0
    skipped_no_candidates = 0

    aggregate_replacements: Counter[tuple[str, str, str]] = Counter()

    raw_files = sorted(REVIEWS_RAW_DIR.glob("*.md"), key=lambda path: path.name.lower())
    for raw_path in raw_files:
        files_scanned += 1
        final_path = REVIEWS_FINAL_DIR / raw_path.name
        if not final_path.exists():
            skipped_missing_final += 1
            continue

        raw_text = raw_path.read_text(encoding="utf-8", errors="ignore")
        final_text = final_path.read_text(encoding="utf-8", errors="ignore")
        raw_body = extract_transcript_body(raw_text)
        final_body = extract_transcript_body(final_text)
        if not raw_body or not final_body:
            skipped_missing_body += 1
            continue

        raw_rel = str(raw_path.relative_to(ROOT_DIR)).replace("\\", "/")
        final_rel = str(final_path.relative_to(ROOT_DIR)).replace("\\", "/")
        final_hash = sha256_text(final_text)
        pair_key = (raw_rel, final_rel, final_hash)
        if pair_key in existing_ingested_keys:
            skipped_already_ingested += 1
            continue

        pair_candidates = collect_replacement_candidates(raw_body, final_body)
        if not pair_candidates:
            skipped_no_candidates += 1
        else:
            aggregate_replacements.update(pair_candidates)

        pairs_ingested += 1
        existing_ingested_keys.add(pair_key)
        cleaned_pairs.append(
            {
                "raw_file": raw_rel,
                "final_file": final_rel,
                "final_hash": final_hash,
                "ingested_at": now_iso,
            }
        )

    replacement_candidates = len(aggregate_replacements)
    filtered_replacements = {
        key: count for key, count in aggregate_replacements.items() if count >= max(args.min_occurrences, 1)
    }
    skipped_low_frequency = replacement_candidates - len(filtered_replacements)

    memory_index: dict[tuple[str, str, str], dict[str, Any]] = {}
    normalized_memory_entries: list[dict[str, Any]] = []
    for entry in memory_entries:
        if not isinstance(entry, dict):
            continue
        source = normalize_whitespace(str(entry.get("source", ""))).lower()
        target = normalize_whitespace(str(entry.get("target", ""))).lower()
        level = str(entry.get("level", "phrase")).lower()
        if level not in {"token", "phrase"}:
            level = "phrase"
        if not source or not target or source == target:
            continue
        try:
            count = int(entry.get("count", 0))
        except (TypeError, ValueError):
            count = 0
        normalized_entry = {
            "source": source,
            "target": target,
            "count": max(count, 0),
            "first_seen_run_id": str(entry.get("first_seen_run_id", run_id)),
            "last_seen_run_id": str(entry.get("last_seen_run_id", run_id)),
            "level": level,
        }
        normalized_memory_entries.append(normalized_entry)
        memory_index[(source, target, level)] = normalized_entry

    rules_added = 0
    rules_updated = 0
    for (source, target, level), count in filtered_replacements.items():
        key = (source, target, level)
        if key in memory_index:
            memory_index[key]["count"] = int(memory_index[key]["count"]) + int(count)
            memory_index[key]["last_seen_run_id"] = run_id
            rules_updated += 1
        else:
            normalized_memory_entries.append(
                {
                    "source": source,
                    "target": target,
                    "count": int(count),
                    "first_seen_run_id": run_id,
                    "last_seen_run_id": run_id,
                    "level": level,
                }
            )
            rules_added += 1

    normalized_memory_entries.sort(key=lambda item: (-int(item["count"]), -len(item["source"]), item["source"]))

    memory_payload = {
        "version": 1,
        "updated_at": now_iso,
        "entries": normalized_memory_entries,
    }
    ingested_payload = {
        "version": 1,
        "updated_at": now_iso,
        "pairs": cleaned_pairs,
    }
    write_json(CORRECTION_MEMORY_PATH, memory_payload)
    write_json(INGESTED_PAIRS_PATH, ingested_payload)

    summary_lines = [
        f"learn_run_id={run_id}",
        f"started_at={now_iso}",
        f"reviews_raw_dir={REVIEWS_RAW_DIR}",
        f"reviews_final_dir={REVIEWS_FINAL_DIR}",
        f"min_occurrences={max(args.min_occurrences, 1)}",
        f"files_scanned={files_scanned}",
        f"pairs_ingested={pairs_ingested}",
        f"replacement_candidates={replacement_candidates}",
        f"rules_added={rules_added}",
        f"rules_updated={rules_updated}",
        f"rules_skipped_low_frequency={skipped_low_frequency}",
        f"skipped_missing_final={skipped_missing_final}",
        f"skipped_already_ingested={skipped_already_ingested}",
        f"skipped_missing_body={skipped_missing_body}",
        f"skipped_no_candidates={skipped_no_candidates}",
        f"correction_memory_entries={len(normalized_memory_entries)}",
        f"ingested_pair_records={len(cleaned_pairs)}",
        f"ended_at={datetime.now().isoformat(timespec='seconds')}",
    ]

    for line in summary_lines:
        log(line)
    write_run_history(summary_lines)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
