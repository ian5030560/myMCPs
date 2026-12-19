"""Turn a user-supplied recording into the small mono mp3 both audio tools send.

Everything that can fail on the input fails here, before any model is called, so a bad input
never costs money (ADR 0005). It comes in two halves: ``open_recording`` checks (and runs in the
tool call), ``compressed`` does the slow work (and runs in the job, ADR 0010).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

from mymcps.core.context import AppContext
from mymcps.core.errors import FFmpegError, InputError
from mymcps.core.ffmpeg import FFmpeg
from mymcps.core.inputs import MediaInput
from mymcps.core.questions import MediaTooLong, PreparedMedia
from mymcps.core.timing import parse_seconds

from . import ffmpeg_ops

BITRATE = "32k"
SAMPLE_RATE = 16000
BYTES_PER_SECOND = 32_000 // 8      # the compressed audio is constant bitrate


MIME = "audio/mpeg"


@dataclass
class Recording:
    """A recording that has been checked: readable, with sound, and a valid range. A download
    is kept until :meth:`close`, so the work that follows can run later (in a job)."""

    media: MediaInput
    start: float        # seconds into the file
    end: float
    duration: float     # of the whole file

    def close(self) -> None:
        """Delete the download, if there was one. Safe to call more than once."""
        self.media.cleanup()

    async def sha256(self) -> str:
        """Digest of the file's bytes: the same recording by any path or URL gives the same."""
        return await asyncio.to_thread(_sha256, self.media.path)


async def open_recording(ctx: AppContext, source: str, start=None, end=None, *,
                         max_seconds: float | None = None) -> Recording:
    """Resolve ``source`` and check it: the first half of preparing, everything that can fail
    on the input. A range longer than ``max_seconds`` is refused with ``MediaTooLong``.

    The caller closes the result; on an error the download is deleted here.
    """
    first = parse_seconds(start, "start")
    last = parse_seconds(end, "end")
    media = await ctx.inputs.resolve(source)
    try:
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
    except BaseException:
        media.cleanup()
        raise
    return Recording(media, first, last, info.duration)


@contextlib.asynccontextmanager
async def compressed(ctx: AppContext, recording: Recording) -> AsyncIterator[PreparedMedia]:
    """The second half: ``recording`` trimmed to its range and compressed. The compressed file
    is removed on exit; the recording itself is left to its owner."""
    out = await ffmpeg_ops.extract_audio(
        ctx.ffmpeg, recording.media.path, start=recording.start or None,
        end=None if recording.end == recording.duration else recording.end,
        bitrate=BITRATE, sample_rate=SAMPLE_RATE)
    try:
        yield PreparedMedia(out, MIME, out.stat().st_size, recording.start,
                            recording.end - recording.start)
    finally:
        with contextlib.suppress(OSError):
            out.unlink()


@contextlib.asynccontextmanager
async def prepare(ctx: AppContext, source: str, start=None, end=None, *,
                  max_seconds: float | None = None) -> AsyncIterator[PreparedMedia]:
    """Both halves at once: resolve, validate, trim to ``start``/``end`` and compress ``source``.

    Temporary files (a download, the compressed audio) are removed on exit, also after errors.
    """
    recording = await open_recording(ctx, source, start, end, max_seconds=max_seconds)
    try:
        async with compressed(ctx, recording) as audio:
            yield audio
    finally:
        recording.close()


async def _probe(ffmpeg: FFmpeg, path: Path):
    try:
        return await ffmpeg.probe(path)
    except FFmpegError as exc:
        raise InputError(f"{path.name} is not readable audio or video: {exc}") from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()
