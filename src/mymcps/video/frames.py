"""Frames of a video, for the agent to look at itself. No model is called.

Every frame taken is saved; only a bounded number of images is attached to the answer, because
images stay in an agent's conversation and are re-sent on every turn, vendors refuse requests
with more than a fixed number of images, and clients limit the size of one tool result.
"""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

from PIL import Image

from mymcps.core import previews
from mymcps.core.context import AppContext
from mymcps.core.errors import InputError
from mymcps.core.timing import format_time, parse_seconds

from . import ffmpeg_ops
from .prepare import check_range, opened
from .sheets import PER_SHEET, build_sheet, sheets_of

DEFAULT_COUNT = 8
DEFAULT_MAX_RETURNED = 32
DEFAULT_MAX_SIDE = 768
SHEET_ATTACH_SIDE = 1536        # a full sheet (four cells of 384 px) is shown at its own size


def pick_evenly(total: int, shown: int) -> list[int]:
    """``shown`` indexes out of ``total``, spread over the whole list, first and last included
    (all of them when there are not more than ``shown``)."""
    if shown >= total:
        return list(range(total))
    if shown == 1:
        return [(total - 1) // 2]
    return [i * (total - 1) // (shown - 1) for i in range(shown)]


class FrameExtractor:
    def __init__(self, ctx: AppContext):
        self._ctx = ctx

    async def extract(self, source: str, *, times: list | None = None, count: int | None = None,
                      start=None, end=None, max_side: int = DEFAULT_MAX_SIDE,
                      grid: bool = False) -> list:
        if times is not None and count is not None:
            raise InputError("Give either `times` or `count`, not both.")
        if max_side < 1:
            raise InputError("`max_side` must be at least 1.")
        async with opened(self._ctx, source) as video:
            moments = self._not_past_the_last_frame(
                video.info, self._moments(video.info, times, count, start, end))
            work = await ffmpeg_ops.extract_frames(
                self._ctx.ffmpeg, video.path, times=moments, max_side=max_side)
            try:
                numbered = enumerate(zip(work, moments, strict=True), 1)
                paths = [self._save(path, moment, number, len(work))
                         for number, (path, moment) in numbered]
            finally:
                for path in work:
                    with contextlib.suppress(OSError):
                        path.unlink()
        lines = [f"[{format_time(m)}] {p}" for m, p in zip(moments, paths, strict=True)]
        head = f"{len(paths)} frame(s) saved:\n" + "\n".join(lines)
        if grid:
            return self._sheets(head, moments, paths)
        return self._frames(head, moments, paths, max_side)

    @staticmethod
    def _moments(info, times, count, start, end) -> list[float]:
        if times is not None:
            if not times:
                raise InputError("`times` is empty; give at least one moment.")
            moments = sorted(parse_seconds(t, "times") for t in times)
            if moments[-1] >= info.duration:
                raise InputError(
                    f"A time in `times` ({format_time(moments[-1])}) is past the end of the "
                    f"video ({format_time(info.duration)}).")
            return moments
        count = DEFAULT_COUNT if count is None else count
        if count < 1:
            raise InputError("`count` must be at least 1.")
        first, last = check_range(info, start, end)
        span = (last - first) / count
        return [first + (i + 0.5) * span for i in range(count)]

    @staticmethod
    def _not_past_the_last_frame(info, moments: list[float]) -> list[float]:
        """A time after the last frame starts has no frame (a slideshow at one frame per second
        has none in its last second), so such a time is moved back onto the last frame."""
        last = max(info.duration - (1 / info.fps if info.fps else 0.1), 0.0)
        return [min(moment, last) for moment in moments]

    def _save(self, work: Path, moment: float, number: int, total: int) -> Path:
        """The file name carries the frame's place in this call, because several frames can
        share a time that is only given to the second (and the random tail has no order)."""
        stamp = format_time(moment).replace(":", "-")
        width = max(2, len(str(total)))
        return self._ctx.outputs.save(work.read_bytes(), "jpg",
                                      prefix=f"frame-{number:0{width}d}-{stamp}")

    def _limit(self) -> int:
        """How many images one answer attaches."""
        return self._ctx.settings.section(self._ctx.server.name).option(
            "max_returned_frames", DEFAULT_MAX_RETURNED)

    def _frames(self, head: str, moments: list[float], paths: list[Path],
                max_side: int) -> list:
        shown = pick_evenly(len(paths), self._limit())
        if len(shown) < len(paths):
            head += _left_out(len(paths) - len(shown), len(shown), "frame")
        answer: list = [head]
        for index in shown:
            answer.append(f"[{format_time(moments[index])}]")
            answer.append(previews.thumbnail(paths[index], max_side))
        return answer

    def _sheets(self, head: str, moments: list[float], paths: list[Path]) -> list:
        """The frames as contact sheets: every sheet saved and listed, a few attached."""
        sheets = []
        for first, stop in sheets_of(len(paths)):
            images = [Image.open(path) for path in paths[first:stop]]
            try:
                picture = build_sheet(images, [format_time(m) for m in moments[first:stop]])
            finally:
                for image in images:
                    image.close()
            buffer = io.BytesIO()
            picture.save(buffer, "JPEG", quality=85)
            span = f"[{format_time(moments[first])}]-[{format_time(moments[stop - 1])}]"
            sheets.append((span, self._ctx.outputs.save(buffer.getvalue(), "jpg", prefix="sheet")))
        head += (f"\n\nContact sheets ({PER_SHEET} frames each, every cell labelled with its "
                 "time):\n" + "\n".join(f"{span} {path}" for span, path in sheets))
        shown = pick_evenly(len(sheets), self._limit())
        if len(shown) < len(sheets):
            head += _left_out(len(sheets) - len(shown), len(shown), "sheet")
        answer: list = [head]
        for index in shown:
            answer.append(sheets[index][0])
            answer.append(previews.thumbnail(sheets[index][1], SHEET_ATTACH_SIDE))
        return answer


def _left_out(missing: int, shown: int, noun: str) -> str:
    these = f"{missing} more {noun} was" if missing == 1 else f"{missing} more {noun}s were"
    more = ", or call again with `grid` to see many frames in few images" if noun == "frame" else ""
    return (f"\n\n{these} saved but not attached, to keep this answer small: {shown} "
            f"{'is' if shown == 1 else 'are'} shown, spread over the whole range. Open any "
            f"other {noun} from its path above{more}.")
