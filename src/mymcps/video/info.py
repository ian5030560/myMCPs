"""What a video is: the facts an agent needs before it decides what to ask."""

from __future__ import annotations

from typing import Any

from mymcps.core.context import AppContext

from .prepare import opened


class VideoInfo:
    def __init__(self, ctx: AppContext):
        self._ctx = ctx

    async def describe(self, source: str) -> dict[str, Any]:
        async with opened(self._ctx, source) as video:
            info = video.info
            return {
                "duration_seconds": round(info.duration, 2),
                "size_bytes": video.media.size,
                "width": info.width,
                "height": info.height,
                "fps": info.fps,
                "video_codec": info.video_codec,
                "has_audio": info.has_audio,
                "audio_codec": info.audio_codec,
            }
