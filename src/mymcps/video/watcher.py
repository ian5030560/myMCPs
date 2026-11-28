"""Answering a question about a video. The whole video goes in one request and is never split
(the same principle as ADR 0005): only the agent knows whether its question survives a split.
"""

from __future__ import annotations

import base64
import contextlib
from collections.abc import AsyncIterator

from mymcps.core.abilities import CHAT, VIDEO_INPUT
from mymcps.core.context import AppContext
from mymcps.core.errors import InputError, ProviderError, UnsupportedCapabilityError
from mymcps.core.timing import shift_cited_times

from .limits import VendorLimits, limits_for
from .prepare import PreparedVideo, prepared
from .upload import uploaded

_CITE = ("\n\nWhere it helps, cite moments in the video as [hh:mm:ss], counted from the start "
         "of this video.")


class Watcher:
    def __init__(self, ctx: AppContext):
        self._ctx = ctx

    async def watch(self, source: str, prompt: str, *, start=None, end=None,
                    timestamps: bool = False, model: str | None = None) -> str:
        resolved = self._ctx.models.resolve("watch", model)
        if resolved.supports(CHAT) is False or resolved.supports(VIDEO_INPUT) is False:
            raise UnsupportedCapabilityError(
                f"{resolved.model} does not read video. Set `watch_model` to a model that does "
                "(for example gemini/gemini-2.5-flash), or look at frames yourself with "
                "`extract_frames`.")
        limits = limits_for(resolved.vendor)
        async with prepared(self._ctx, source, start, end, inline_bytes=limits.inline_bytes,
                            max_seconds=limits.max_seconds) as video:
            question = prompt + (_CITE if timestamps else "")
            async with self._video_part(resolved, video, limits) as part:
                reply = await self._ctx.llm.complete(resolved, [{"role": "user", "content": [
                    {"type": "text", "text": question}, part]}])
            offset = video.offset
        if not reply:
            raise ProviderError(f"{resolved.model} returned an empty answer.")
        if not timestamps:
            return reply
        answer, found = shift_cited_times(reply, offset)
        if not found:
            raise UnsupportedCapabilityError(
                f"{resolved.model} gave no timestamps in its answer. Call again without "
                "`timestamps`, or ask for the moments in the `prompt`.")
        return answer

    @contextlib.asynccontextmanager
    async def _video_part(self, resolved, video: PreparedVideo,
                          limits: VendorLimits) -> AsyncIterator[dict]:
        """The message part that carries the video: inline when small, else uploaded.

        An upload is always deleted on exit, also after an error.
        """
        small = limits.inline_bytes is None or video.size <= limits.inline_bytes
        if small or not limits.files_api:
            yield _inline(video)        # no way to upload: the vendor's own error is passed on
            return
        advice = ("Use a shorter range with `start` and `end`, or look at frames yourself with "
                  "`extract_frames`.")
        if limits.max_bytes is not None and video.size > limits.max_bytes:
            raise InputError(
                f"The video is {video.size / 1e6:.0f} MB after compression, over the "
                f"{limits.max_bytes / 1e6:.0f} MB {resolved.vendor} takes. " + advice)
        async with uploaded(self._ctx, resolved, video) as part:
            yield part


def _inline(video: PreparedVideo) -> dict:
    data = base64.b64encode(video.path.read_bytes()).decode()
    return {"type": "file", "file": {"file_data": f"data:{video.mime};base64,{data}",
                                     "format": video.mime}}
