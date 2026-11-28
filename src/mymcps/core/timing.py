"""Times as the tools read and write them: ``start``/``end`` arguments, and the ``[hh:mm:ss]``
marks in their output. Shared by the audio and video servers, so both count and print alike.

A time always counts from the start of the original recording, also when ``start`` was given.
"""

from __future__ import annotations

import re

from .errors import FFmpegError, InputError
from .ffmpeg import FFmpeg

# [mm:ss] or [hh:mm:ss], as a model writes it when asked to cite moments; also a range inside one
# pair of brackets, [mm:ss-mm:ss] (hyphen, en or em dash, or "to").
_TIME = r"(\d{1,3}):(\d{2})(?::(\d{2}))?"
_CITED = re.compile(rf"\[{_TIME}(?:(\s*(?:-|–|—|to)\s*){_TIME})?\]")


def format_time(seconds: float) -> str:
    total = int(max(seconds, 0) + 0.5)          # rounded, half up (not Python's round-to-even)
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def parse_seconds(value, name: str) -> float | None:
    """``value`` (seconds, mm:ss or hh:mm:ss) as seconds; None when it was not given."""
    if value is None:
        return None
    try:
        seconds = FFmpeg.parse_timestamp(value)
    except FFmpegError as exc:
        raise InputError(f"`{name}`: {exc}") from exc
    if seconds < 0:
        raise InputError(f"`{name}` cannot be negative.")
    return seconds


def shift_cited_times(text: str, offset: float) -> tuple[str, int]:
    """Rewrite every cited time in ``text`` onto the original recording.

    A model hears only the part that was sent, so the times it cites count from that part's
    start. Returns the new text and how many times were found.
    """
    def moved(first: str, second: str, third: str | None) -> str:
        if third is None:
            seconds = int(first) * 60 + int(second)
        else:
            seconds = int(first) * 3600 + int(second) * 60 + int(third)
        return format_time(offset + seconds)

    def shifted(match: re.Match) -> str:
        a, b, c, joint, d, e, f = match.groups()
        if joint is None:
            return f"[{moved(a, b, c)}]"
        return f"[{moved(a, b, c)}{joint}{moved(d, e, f)}]"

    return _CITED.subn(shifted, text)
