from __future__ import annotations

import sys
from typing import TextIO


def configure_text_stream(stream: TextIO | None) -> None:
    """Make a text stream safe for Unicode filenames on Windows consoles."""
    if stream is None:
        return

    reconfigure = getattr(stream, "reconfigure", None)
    if not callable(reconfigure):
        return

    try:
        reconfigure(encoding="utf-8", errors="backslashreplace")
    except (OSError, ValueError):
        try:
            reconfigure(errors="backslashreplace")
        except (OSError, ValueError):
            return


def configure_console_streams() -> None:
    configure_text_stream(sys.stdout)
    configure_text_stream(sys.stderr)
