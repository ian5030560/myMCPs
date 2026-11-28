"""Open a user-supplied video and check it, before any model is called.

Everything that can fail on the input fails here, so a bad input never costs money.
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
from mymcps.core.timing import parse_seconds

MAX_HEIGHT = 720        # a re-encoded video is at most this many pixels high


@dataclass
class OpenedVideo:
    media: MediaInput
    info: MediaInfo

    @property
    def path(self) -> Path:
        return self.media.path


@contextlib.asynccontextmanager
async def opened(ctx: AppContext, source: str) -> AsyncIterator[OpenedVideo]:
    """Resolve ``source`` (a path or an http(s) URL) and check that it is a readable video.

    A download is removed on exit, also after errors.
    """
    async with await ctx.inputs.resolve(source) as media:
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
        yield OpenedVideo(media, info)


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


# What to do about a video that is too long for one request, whoever found out: this server
# (a vendor with a fixed cap) or the provider (whose own words come first).
TOO_LONG_ADVICE = (
    "`watch_video` never splits a video, because only you know whether your question survives "
    "being split. Either (1) look at it part by part with `start` and `end`, carrying your "
    "notes so far into the next `prompt`, or (2) look at frames yourself with `extract_frames`.")


class VideoTooLong(InputError):
    """The range asked for is longer than one request takes; it comes with the way forward."""

    def __init__(self, seconds: float, limit: float):
        super().__init__(
            f"The video is {_length(seconds)} long, over the {_length(limit)} one request takes. "
            + TOO_LONG_ADVICE)


def _length(seconds: float) -> str:
    if seconds >= 3600:
        return f"{seconds / 3600:.1f} hours"
    if seconds >= 60:
        return f"{seconds / 60:.1f} minutes"
    return f"{seconds:.0f} seconds"


@dataclass
class PreparedVideo:
    path: Path          # the file to send (removed when the context exits, if it is a copy)
    mime: str
    size: int           # bytes of `path`
    offset: float       # seconds into the original video where this video starts
    duration: float     # seconds of video in `path`


@contextlib.asynccontextmanager
async def prepared(ctx: AppContext, source: str, start=None, end=None, *,
                   inline_bytes: int | None = None,
                   max_seconds: float | None = None) -> AsyncIterator[PreparedVideo]:
    """Open ``source``, check it and cut it to ``start``/``end``, ready to send in one request.

    The video is re-encoded (at most 720 px high, sound kept as mono) only when it has to be: when
    a range is cut out, or when the file is over ``inline_bytes``. Otherwise the original file is
    sent as it is, because re-encoding a long video takes minutes.

    A range longer than ``max_seconds`` is refused with ``VideoTooLong`` before anything is
    re-encoded.

    Everything that can fail fails here, before any model is called. Temporary files (a download,
    the re-encoded copy) are removed on exit, also after errors.
    """
    async with opened(ctx, source) as video:
        first, last = check_range(video.info, start, end)
        if max_seconds is not None and last - first > max_seconds:
            raise VideoTooLong(last - first, max_seconds)
        cut = first > 0 or last < video.info.duration
        too_big = inline_bytes is not None and video.media.size > inline_bytes
        if not (cut or too_big):
            yield PreparedVideo(video.path, video.media.mime, video.media.size,
                                first, last - first)
            return
        copy = await ctx.ffmpeg.compress(
            video.path, max_height=MAX_HEIGHT, mono=True, start=first or None,
            end=last if last < video.info.duration else None)
        try:
            yield PreparedVideo(copy, "video/mp4", copy.stat().st_size, first, last - first)
        finally:
            with contextlib.suppress(OSError):
                copy.unlink()
