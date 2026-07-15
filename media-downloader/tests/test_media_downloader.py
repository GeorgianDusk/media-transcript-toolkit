from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import stat
import tempfile


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "download_media.py"
SPEC = importlib.util.spec_from_file_location("download_media", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Could not load {SCRIPT}")
download_media = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(download_media)


def make_executable(path: Path, body: str = "") -> Path:
    if os.name == "nt":
        path = path.with_suffix(".cmd")
        path.write_text("@echo off\n" + body + "\nexit /b 0\n", encoding="ascii")
    else:
        path.write_text("#!/usr/bin/env sh\n" + body + "\nexit 0\n", encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def test_supported_hosts() -> None:
    assert download_media.is_supported_url("https://x.com/i/spaces/1DxLdveqkEQxm")
    assert download_media.is_supported_url("https://www.youtube.com/watch?v=abc")
    assert download_media.is_supported_url("https://youtu.be/abc")
    assert not download_media.is_supported_url("https://example.com/video")
    assert not download_media.is_supported_url("file:///tmp/video")


def test_dry_run_and_defaults() -> None:
    with tempfile.TemporaryDirectory(prefix="downloader-test-", dir=Path(__file__).parent) as tmp:
        root = Path(tmp)
        urls = root / "urls.txt"
        urls.write_text(
            "https://x.com/i/spaces/1DxLdveqkEQxm\nhttps://www.youtube.com/watch?v=abc\n",
            encoding="utf-8",
        )
        yt_dlp = make_executable(root / "yt-dlp")
        ffmpeg = make_executable(root / "ffmpeg")
        output = root / "downloads"
        code = download_media.main(
            [
                "--urls-file",
                str(urls),
                "--output-dir",
                str(output),
                "--yt-dlp-path",
                str(yt_dlp),
                "--ffmpeg-path",
                str(ffmpeg),
                "--audio-only",
                "--download-section",
                "*00:00:00-00:00:30",
                "--dry-run",
            ]
        )
        assert code == 0
        assert output.is_dir()


def test_cookie_shape() -> None:
    with tempfile.TemporaryDirectory(prefix="cookie-test-", dir=Path(__file__).parent) as tmp:
        cookie_file = Path(tmp) / "cookies.txt"
        cookie_file.write_text(
            "# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t1893456000\tauth_token\tfake\n",
            encoding="utf-8",
        )
        assert download_media.is_netscape_cookie_file(cookie_file)
        cookie_file.write_text("not cookies", encoding="utf-8")
        assert not download_media.is_netscape_cookie_file(cookie_file)


def test_friendly_errors() -> None:
    cookies = Path("cookies.txt")
    assert "guest-token" in download_media.friendly_error("ERROR: Bad guest token", "none", cookies, None)
    assert "media processing" in download_media.friendly_error(
        "WARNING: Bad guest token\nERROR: ffmpeg exited with code -11", "none", cookies, None
    )
    assert "authentication" in download_media.friendly_error("HTTP Error 401", "none", cookies, None)
    assert "could not be read" in download_media.friendly_error(
        "Could not copy Chrome cookie database", "browser", cookies, "chrome"
    )


if __name__ == "__main__":
    test_supported_hosts()
    test_dry_run_and_defaults()
    test_cookie_shape()
    test_friendly_errors()
    print("media downloader core tests passed")
