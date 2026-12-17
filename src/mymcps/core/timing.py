"""Times as the tools read and write them: ``start``/``end`` arguments, and the ``[hh:mm:ss]``
marks in their output. Shared by the audio and video servers, so both count and print alike.

A time always counts from the start of the original recording, also when ``start`` was given.
"""

from __future__ import annotations

import logging
import re

from .errors import InputError

log = logging.getLogger(__name__)

# [mm:ss] or [hh:mm:ss], as a model writes it when asked to cite moments; also a range inside one
# pair of brackets, [mm:ss-mm:ss] (hyphen, en or em dash, or "to").
_TIME = r"(\d{1,3}):(\d{2})(?::(\d{2}))?"
_CITED = re.compile(rf"\[{_TIME}(?:(\s*(?:-|–|—|to)\s*){_TIME})?\]")


def format_time(seconds: float) -> str:
    total = int(max(seconds, 0) + 0.5)          # rounded, half up (not Python's round-to-even)
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def parse_timestamp(value: float | int | str) -> float:
    """Seconds as a number, or ``[HH:]MM:SS[.ms]`` string -> seconds."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        pass
    parts = text.split(":")
    if not 2 <= len(parts) <= 3:
        raise ValueError(f"Invalid timestamp: {value!r}")
    try:
        nums = [float(p) for p in parts]
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp: {value!r}") from exc
    seconds = 0.0
    for n in nums:
        seconds = seconds * 60 + n
    return seconds


def parse_seconds(value, name: str) -> float | None:
    """``value`` (seconds, mm:ss or hh:mm:ss) as seconds; None when it was not given."""
    if value is None:
        return None
    try:
        seconds = parse_timestamp(value)
    except ValueError as exc:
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


def cite_request(noun: str) -> str:
    """The sentence added to a question when moments are wanted, for a "video" or "recording".

    The wording is what keeps a model writing ``[hh:mm:ss]``: a shorter request ("cite moments
    as [hh:mm:ss]") was followed in 2 of 38 answers and ignored altogether in 7
    (video-manual-findings 01).
    """
    return (f"\n\nWhen you mention a moment in the {noun}, write it inside square brackets as "
            f"[hh:mm:ss], for example [00:01:23], counted from the start of this {noun}. Always "
            "use the square brackets and all three parts, even for a short "
            f"{noun}; never write a bare time such as 00:05 or 0:05.")


def move_cited_times(text: str, offset: float, model: str) -> str:
    """``text`` with its cited times moved onto the original recording by ``offset`` seconds.

    An answer with no marks is still returned, because the provider has been paid for it and its
    times may well be right. When ``offset`` is not zero they are not, so the answer says what to
    add instead; rewriting bare times such as "10:30" would change numbers that are not times
    in the recording.
    """
    moved, found = shift_cited_times(text, offset)
    if found or not offset:
        return moved
    log.warning("%s wrote no [hh:mm:ss] marks in its answer, so its times were not moved by "
                "start (%s s)", model, f"{offset:g}")
    return (f"{text}\n\nNote: the model wrote no [hh:mm:ss] marks, so the times in this answer "
            f"were not moved by `start`; add {offset:g} s ({format_time(offset)}) to any time it "
            "mentions.")
