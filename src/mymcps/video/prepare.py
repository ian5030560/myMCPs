"""Open a user-supplied video and check it, before any model is called.

Everything that can fail on the input fails here, so a bad input never costs money. For a question
it comes in two halves: ``open_video`` checks (and runs in the tool call), ``prepared`` does the
slow work, cutting and re-encoding (and may run in a job, ADR 0010).
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

from mymcps.core.context import AppContext
from mymcps.core.errors import FFmpegError, InputError
from mymcps.core.ffmpeg import MediaInfo
from mymcps.core.inputs import MediaInput
from mymcps.core.questions import MediaTooLong, PreparedMedia
from mymcps.core.timing import parse_seconds

from . import ffmpeg_ops

MAX_HEIGHT = 720        # a re-encoded video is at most this many pixels high


@dataclass
class Video:
    """A video that has been checked: readable, with a video stream, a valid range and a length
    within the vendor's cap. A download is kept until :meth:`close`, so the work that follows can
    run later (in a job)."""

    media: MediaInput
    info: MediaInfo
    start: float        # seconds into the video
    end: float

    @property
    def path(self) -> Path:
        return self.media.path

    def close(self) -> None:
        """Delete the download, if there was one. Safe to call more than once."""
        self.media.cleanup()

    async def sha256(self) -> str:
        """Digest of the file's bytes: the same video by any path or URL gives the same."""
        return await self.media.sha256()


@contextlib.asynccontextmanager
async def opened(ctx: AppContext, source: str) -> AsyncIterator[Video]:
    """Resolve ``source`` (a path or an http(s) URL) and check that it is a readable video, with
    no range: for the tools that call no model. A download is removed on exit, also after errors.
    """
    async with await ctx.inputs.resolve(source) as media:
        info = await _probe(ctx, media, source)
        yield Video(media, info, 0.0, info.duration)


async def open_video(ctx: AppContext, source: str, start=None, end=None, *,
                     max_seconds: float | None = None) -> Video:
    """Resolve ``source`` and check it: the first half of preparing, everything that can fail on
    the input. A range longer than ``max_seconds`` is refused with ``MediaTooLong``.

    The caller closes the result; on an error the download is deleted here.
    """
    media = await ctx.inputs.resolve(source)
    try:
        info = await _probe(ctx, media, source)
        first, last = check_range(info, start, end)
        if max_seconds is not None and last - first > max_seconds:
            raise MediaTooLong(last - first, max_seconds)
    except BaseException:
        media.cleanup()
        raise
    return Video(media, info, first, last)


async def _probe(ctx: AppContext, media: MediaInput, source: str) -> MediaInfo:
    try:
        info = await ctx.ffmpeg.probe(media.path)
    except FFmpegError as exc:
        if media.is_temp:
            raise InputError(
                f"{source} does not serve a video file (ffmpeg cannot read what it "
                "returned, which is usually a web page). Download the video first and "
                "pass the file.") from exc
        raise InputError(f"{media.path.name} is not a readable video: {exc}") from exc
    if not info.has_video:
        raise InputError(f"{media.path.name} has no video stream.")
    return info


def check_range(info: MediaInfo, start, end) -> tuple[float, float]:
    """``start`` and ``end`` as seconds inside the video, or an error."""
    first = parse_seconds(start, "start") or 0.0
    last = parse_seconds(end, "end")
    last = info.duration if last is None else min(last, info.duration)
    if first >= info.duration:
        raise InputError(
            f"`start` ({first:g} s) is at or past the end of the video ({info.duration:g} s).")
    if first >= last:
        raise InputError(f"`start` ({first:g} s) must be before `end` ({last:g} s).")
    return first, last


@contextlib.asynccontextmanager
async def prepared(ctx: AppContext, video: Video, *,
                   inline_bytes: int | None = None) -> AsyncIterator[PreparedMedia]:
    """The second half: ``video`` cut to its range, ready to send in one request.

    The video is re-encoded (at most 720 px high, sound kept as mono) only when it has to be: when
    a range is cut out, or when the file is over ``inline_bytes``. Otherwise the original file is
    sent as it is, because re-encoding a long video takes minutes. The re-encoded copy is removed
    on exit; the video itself is left to its owner.
    """
    first, last = video.start, video.end
    cut = first > 0 or last < video.info.duration
    too_big = inline_bytes is not None and video.media.size > inline_bytes
    if not (cut or too_big):
        yield PreparedMedia(video.media.path, video.media.mime, video.media.size,
                            first, last - first)
        return
    copy = await ffmpeg_ops.compress(
        ctx.ffmpeg, video.media.path, max_height=MAX_HEIGHT, mono=True, start=first or None,
        end=last if last < video.info.duration else None)
    try:
        yield PreparedMedia(copy, "video/mp4", copy.stat().st_size, first, last - first)
    finally:
        with contextlib.suppress(OSError):
            copy.unlink()
