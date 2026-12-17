"""Turn a user-supplied recording into the small mono mp3 both audio tools send.

Everything that can fail on the input fails here, before any model is called, so a bad input
never costs money (ADR 0005).
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from pathlib import Path

from mymcps.core.context import AppContext
from mymcps.core.errors import FFmpegError, InputError
from mymcps.core.ffmpeg import FFmpeg
from mymcps.core.questions import MediaTooLong, PreparedMedia
from mymcps.core.timing import parse_seconds

from . import ffmpeg_ops

BITRATE = "32k"
SAMPLE_RATE = 16000
BYTES_PER_SECOND = 32_000 // 8      # the compressed audio is constant bitrate


MIME = "audio/mpeg"


@contextlib.asynccontextmanager
async def prepare(ctx: AppContext, source: str, start=None, end=None, *,
                  max_seconds: float | None = None) -> AsyncIterator[PreparedMedia]:
    """Resolve, validate, trim to ``start``/``end`` and compress ``source``.

    A range longer than ``max_seconds`` is refused with ``MediaTooLong`` before anything
    is compressed.

    Temporary files (a download, the compressed audio) are removed on exit, also after errors.
    """
    first = parse_seconds(start, "start")
    last = parse_seconds(end, "end")
    async with await ctx.inputs.resolve(source) as media:
        info = await _probe(ctx.ffmpeg, media.path)
        if not info.has_audio:
            raise InputError(f"{media.path.name} has no audio stream.")
        first = first or 0.0
        last = info.duration if last is None else min(last, info.duration)
        if first >= info.duration:
            raise InputError(
                f"`start` ({first:g} s) is at or past the end of the recording "
                f"({info.duration:g} s).")
        if first >= last:
            raise InputError(f"`start` ({first:g} s) must be before `end` ({last:g} s).")
        if max_seconds is not None and last - first > max_seconds:
            raise MediaTooLong(last - first, max_seconds)
        compressed = await ffmpeg_ops.extract_audio(
            ctx.ffmpeg, media.path, start=first or None,
            end=None if last == info.duration else last,
            bitrate=BITRATE, sample_rate=SAMPLE_RATE)
        try:
            yield PreparedMedia(compressed, MIME, compressed.stat().st_size, first, last - first)
        finally:
            with contextlib.suppress(OSError):
                compressed.unlink()


async def _probe(ffmpeg: FFmpeg, path: Path):
    try:
        return await ffmpeg.probe(path)
    except FFmpegError as exc:
        raise InputError(f"{path.name} is not readable audio or video: {exc}") from exc
