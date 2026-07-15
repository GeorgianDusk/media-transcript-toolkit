#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from urllib.parse import urlparse


SUPPORTED_HOSTS = {
    "x.com",
    "twitter.com",
    "mobile.twitter.com",
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
}


def tool_root() -> Path:
    return Path(__file__).resolve().parents[1]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    root = tool_root()
    parser = argparse.ArgumentParser(
        description="Download X/Twitter and YouTube media with safe yt-dlp defaults."
    )
    parser.add_argument("--urls-file", default=str(root / "urls.txt"))
    parser.add_argument("--output-dir", default=str(root / "downloads"))
    parser.add_argument("--cookies-file", default=str(root / "cookies.txt"))
    parser.add_argument("--yt-dlp-path")
    parser.add_argument("--ffmpeg-path")
    parser.add_argument("--cookies-from-browser")
    parser.add_argument("--output-template", default="%(extractor)s_%(uploader)s_%(id)s.%(ext)s")
    parser.add_argument("--concurrent-fragments", type=int, default=16)
    parser.add_argument("--download-section")
    parser.add_argument("--audio-only", action="store_true")
    parser.add_argument("--allow-any-site", action="store_true")
    parser.add_argument("--allow-playlists", action="store_true")
    parser.add_argument("--no-cookies", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--extra-yt-dlp-arg",
        action="append",
        default=[],
        help="Pass one advanced argument to yt-dlp; repeat as needed.",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.concurrent_fragments <= 64:
        parser.error("--concurrent-fragments must be between 1 and 64")
    if args.no_cookies and args.cookies_from_browser:
        parser.error("choose either --no-cookies or --cookies-from-browser, not both")
    return args


def resolve_executable(
    explicit_path: str | None,
    local_names: list[str],
    command_name: str,
    required: bool,
) -> str | None:
    if explicit_path:
        path = Path(explicit_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Executable path not found: {path}")
        return str(path.resolve())

    root = tool_root()
    for name in local_names:
        local_path = root / name
        if local_path.is_file():
            return str(local_path.resolve())

    discovered = shutil.which(command_name)
    if discovered:
        return discovered
    if required:
        raise FileNotFoundError(
            f"{command_name} was not found. Install it or pass --{command_name}-path."
        )
    return None


def is_supported_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in SUPPORTED_HOSTS:
        return True
    return host.endswith(".twitter.com") or host.endswith(".youtube.com") or host.endswith(
        ".youtube-nocookie.com"
    )


def read_urls(path: Path) -> list[str]:
    if not path.is_file():
        raise FileNotFoundError(
            f"URL file not found: {path}. Copy urls.example.txt to urls.txt and add one X or YouTube URL per line."
        )
    urls = [
        line.strip()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not urls:
        raise ValueError(f"No URLs found in {path}.")
    return urls


def is_netscape_cookie_file(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
        for index, raw_line in enumerate(handle):
            if index >= 50:
                break
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("# Netscape HTTP Cookie File"):
                return True
            if line.startswith("#HttpOnly_"):
                line = line[len("#HttpOnly_") :]
            if line.startswith("#"):
                continue
            if len(line.split("\t")) >= 7:
                return True
    return False


def command_preview(command: list[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(command)
    return shlex.join(command)


def friendly_error(output: str, auth_mode: str, cookies_file: Path, browser: str | None) -> str:
    # ffmpeg failures can be preceded by unrelated extractor warnings. Prefer the
    # terminal media-processing error so the suggested fix matches the failure.
    if re.search(r"ffmpeg exited with code|ffmpeg.*not found|ffmpeg.*required", output, re.IGNORECASE):
        return "Download failed during media processing. Install ffmpeg, pass --ffmpeg-path, or update ffmpeg and retry."

    checks: list[tuple[str, str]] = [
        (
            r"does not look like a Netscape format cookies file|invalid length .*cookie file",
            f"The cookies file is invalid. Export a fresh Netscape-format cookies.txt, replace {cookies_file}, or use --no-cookies for public media.",
        ),
        (
            r"Could not copy .*cookie database|database is locked",
            f"Browser cookies could not be read from {browser}. Close the browser and try again, use a different browser source, or export a fresh cookies.txt.",
        ),
        (
            r"Bad guest token|guest token",
            "X's no-login guest-token flow failed. Update yt-dlp, retry later, or use browser/a fresh cookies.txt authentication.",
        ),
        (
            r"Failed to decrypt with DPAPI|failed to decrypt|could not decrypt",
            "Browser cookies were found but could not be decrypted. Use the same OS user/session, another browser source, or a fresh cookies.txt.",
        ),
        (
            r"No video formats found|no formats found|No video could be found|There is no video|not a recorded Space|Space.*not.*record|Video unavailable",
            "No downloadable media was found. The item may be unavailable, the X Space may not have been recorded, or the service may not expose a downloadable format.",
        ),
        (
            r"Unsupported URL|No suitable extractor",
            "yt-dlp does not support this URL. This tool accepts X/Twitter and YouTube URLs by default; --allow-any-site only removes the local host check.",
        ),
        (
            r"ffmpeg.*not found|ffmpeg.*required|m3u8|merge",
            "Download failed during media processing. Install ffmpeg, pass --ffmpeg-path, or update ffmpeg and retry.",
        ),
        (
            r"timed out|Temporary failure|NameResolutionFailure|Could not resolve|network|TLS|SSL",
            "Network failure while contacting the media service. Retry later or check network/VPN/firewall settings.",
        ),
    ]
    for pattern, message in checks:
        if re.search(pattern, output, flags=re.IGNORECASE):
            return message

    if re.search(
        r"login required|sign in to confirm|not authorized|unauthorized|HTTP Error 401|HTTP Error 403|forbidden|private|protected|age-restricted|authentication|Could not authenticate",
        output,
        flags=re.IGNORECASE,
    ):
        if auth_mode == "file":
            return "The service rejected the current cookies file. Export fresh cookies from an account that can view the media, then retry."
        if auth_mode == "browser":
            return "The service rejected the browser session. Confirm that the browser is logged into an account that can view the media, then retry."
        return "This media requires authentication. Use --cookies-from-browser or a fresh Netscape-format cookies.txt from an account that can view it."

    return "yt-dlp failed. Update yt-dlp first; if the URL is restricted, retry with browser cookies or a fresh cookies.txt."


def build_command(args: argparse.Namespace, urls_file: Path, output_dir: Path, urls: list[str]) -> list[str]:
    yt_dlp = resolve_executable(args.yt_dlp_path, ["yt-dlp.exe", "yt-dlp"], "yt-dlp", True)
    ffmpeg = resolve_executable(args.ffmpeg_path, ["ffmpeg.exe", "ffmpeg"], "ffmpeg", False)
    needs_ffmpeg = args.audio_only or bool(args.download_section) or any("/i/spaces/" in url for url in urls)
    if needs_ffmpeg and not ffmpeg:
        raise FileNotFoundError(
            "ffmpeg is required for recorded X Spaces, --download-section, and --audio-only. Install it or pass --ffmpeg-path."
        )

    command = [
        str(yt_dlp),
        "--batch-file",
        str(urls_file),
        "--paths",
        str(output_dir),
        "--output",
        args.output_template,
        "--no-overwrites",
        "--ignore-errors",
        "--no-mtime",
        "--concurrent-fragments",
        str(args.concurrent_fragments),
    ]
    if not args.allow_playlists:
        command.append("--no-playlist")
    if args.cookies_from_browser:
        command.extend(["--cookies-from-browser", args.cookies_from_browser])
    elif not args.no_cookies and Path(args.cookies_file).is_file():
        command.extend(["--cookies", str(Path(args.cookies_file).resolve())])
    if ffmpeg:
        command.extend(["--ffmpeg-location", ffmpeg])
    if args.audio_only:
        command.extend(["--extract-audio", "--audio-format", "m4a"])
    if args.download_section:
        command.extend(["--download-sections", args.download_section])
    command.extend(args.extra_yt_dlp_arg)
    return command


def main(argv: list[str] | None = None) -> int:
    try:
        args = parse_args(argv)
        urls_file = Path(args.urls_file).expanduser().resolve()
        output_dir = Path(args.output_dir).expanduser().resolve()
        cookies_file = Path(args.cookies_file).expanduser().resolve()
        urls = read_urls(urls_file)
        if not args.allow_any_site:
            unsupported = next((url for url in urls if not is_supported_url(url)), None)
            if unsupported:
                raise ValueError(
                    f"Unsupported host rejected: {unsupported}. X/Twitter and YouTube are enabled by default; use --allow-any-site to let yt-dlp try another site."
                )
        if not args.no_cookies and not args.cookies_from_browser and cookies_file.is_file():
            if not is_netscape_cookie_file(cookies_file):
                raise ValueError(
                    f"Cookies file exists but does not look like Netscape cookies.txt: {cookies_file}. Export a fresh cookies.txt or use --no-cookies for public media."
                )

        output_dir.mkdir(parents=True, exist_ok=True)
        command = build_command(args, urls_file, output_dir, urls)
        auth_mode = "browser" if args.cookies_from_browser else ("file" if "--cookies" in command else "none")
        if auth_mode == "browser":
            print(f"Using browser cookies from {args.cookies_from_browser}. Cookie contents will not be printed.")
        elif auth_mode == "file":
            print("Using cookies file for auth. Cookie contents were not read or printed.")
        else:
            print("No cookies file in use.")
        print(f"Media URLs: {len(urls)}")
        print(f"Output folder: {output_dir}")
        preview = command_preview(command)
        if args.dry_run:
            print("Dry run only. Command:")
            print(preview)
            return 0

        print("Starting download...")
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        output = completed.stdout or ""
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
        if completed.returncode:
            message = friendly_error(output, auth_mode, cookies_file, args.cookies_from_browser)
            tail = "\n".join(output.splitlines()[-12:])
            raise RuntimeError(f"{message}\n\nLast yt-dlp output:\n{tail}")
        print("Done.")
        return 0
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
