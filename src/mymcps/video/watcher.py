"""Answering a question about a video. The whole video goes in one request and is never split
(the same principle as ADR 0005): only the agent knows whether its question survives a split. The
steps are the ones every media question shares (ADR 0009).
"""

from __future__ import annotations

import base64

from mymcps.core.abilities import VIDEO_INPUT
from mymcps.core.questions import MediaLimits, MediaQuestion, PreparedMedia

from .limits import limits_for
from .prepare import Video, open_video, prepared


class Watcher(MediaQuestion):
    purpose = "watch"
    ability = VIDEO_INPUT
    noun = "video"
    tool = "watch_video"
    advice = (
        "`watch_video` never splits a video, because only you know whether your question "
        "survives being split. Either (1) look at it part by part with `start` and `end`, "
        "carrying your notes so far into the next `prompt`, or (2) look at frames yourself with "
        "`extract_frames`.")

    def cannot_read(self, resolved) -> str:
        return (f"{resolved.model} does not read video. Set `watch_model` to a model that does "
                "(for example gemini/gemini-2.5-flash), or look at frames yourself with "
                "`extract_frames`.")

    def limits_for(self, vendor: str) -> MediaLimits:
        return limits_for(vendor)

    async def open(self, source: str, start, end, limits: MediaLimits) -> Video:
        return await open_video(self._ctx, source, start, end, max_seconds=limits.max_seconds)

    def prepared(self, opened: Video, limits: MediaLimits):
        return prepared(self._ctx, opened, inline_bytes=limits.inline_bytes)

    def inline_part(self, media: PreparedMedia) -> dict:
        data = base64.b64encode(media.path.read_bytes()).decode()
        return {"type": "file", "file": {"file_data": f"data:{media.mime};base64,{data}",
                                         "format": media.mime}}
