from __future__ import annotations

from typing import Any

from mymcps.core.abilities import WATCHES_VIDEO
from mymcps.core.server import BaseMediaServer
from mymcps.core.spec import Purpose, SectionField, ServerSpec

from .frames import DEFAULT_MAX_SIDE, FrameExtractor
from .info import VideoInfo
from .watcher import Watcher


class VideoServer(BaseMediaServer):
    spec = ServerSpec("video", purposes=(
        Purpose("watch", "summaries, Q&A and timestamped analysis of videos", WATCHES_VIDEO),
    ), fields=(
        # How many images extract_frames attaches to one answer (the rest are saved and listed).
        SectionField("max_returned_frames", positive=True),
    ))
    instructions = (
        "Understand videos. `source` is a local path or an http(s) URL of a video file (not a "
        "web page). `start` and `end` take seconds, mm:ss or hh:mm:ss.")
    default_port = 8702

    def register_tools(self) -> None:
        info, frames, watcher = VideoInfo(self.ctx), FrameExtractor(self.ctx), Watcher(self.ctx)

        @self.mcp.tool()
        async def watch_video(source: str, prompt: str, start: str | float | None = None,
                              end: str | float | None = None, timestamps: bool = False,
                              model: str | None = None) -> str:
            """Answer a question about a video by giving the whole video, sound included, to a
            model that reads video: what happens, who says what, what is on screen and when.
            The video is sent in one request and never split, so the answer can span it. A very
            large video is compressed first; one that is still too long fails with advice.

            Args:
                source: Local path or http(s) URL of the video file (not a web page).
                prompt: What you want to know.
                start: Where to begin (seconds, mm:ss or hh:mm:ss). Defaults to the beginning.
                end: Where to stop. Defaults to the end.
                timestamps: Ask the model to cite moments as [hh:mm:ss], counted from the start
                    of the original video. An answer with no such marks is still returned; with
                    `start` it ends with a note saying how many seconds to add.
                model: Model alias or LiteLLM string. Defaults to the configured `watch_model`.
            """
            return await watcher.watch(source, prompt, start=start, end=end,
                                       timestamps=timestamps, model=model)

        @self.mcp.tool()
        async def video_info(source: str) -> dict[str, Any]:
            """Facts about a video: duration, file size, resolution, frame rate, codecs and
            whether it has sound. Calls no model; use it to pick `start` and `end` before asking
            about a long video.

            Args:
                source: Local path or http(s) URL of the video file.
            """
            return await info.describe(source)

        @self.mcp.tool()
        async def extract_frames(source: str, times: list[str | float] | None = None,
                                 count: int | None = None, start: str | float | None = None,
                                 end: str | float | None = None,
                                 max_side: int = DEFAULT_MAX_SIDE, grid: bool = False) -> list:
            """Take frames from a video and look at them yourself. Calls no model. Every frame
            is saved to the output folder and listed with its time and path; only a limited
            number of images is attached, spread over the whole range, and the answer says how
            many were left out. Times are shown to the second, so several frames can carry the
            same time: the list and the attached images are in time order, and each file name
            starts with the frame's number in this answer (`frame-03-...`).

            Give `times` or `count`, not both; with neither you get 8 frames spread evenly.

            Args:
                source: Local path or http(s) URL of the video file.
                times: Moments to take, as seconds, mm:ss or hh:mm:ss, counted from the start of
                    the whole video.
                count: How many frames to spread evenly over `start` to `end`.
                start: Where the range begins for `count` (default: the beginning).
                end: Where the range stops for `count` (default: the end).
                max_side: Longest side of a frame in pixels (smaller frames are not enlarged).
                grid: Attach contact sheets instead of single frames: 16 frames per image
                    (4 by 4), each cell labelled with its time. Use it to look at many moments
                    with few images. The single frames are still saved and listed.
            """
            return await frames.extract(source, times=times, count=count, start=start, end=end,
                                        max_side=max_side, grid=grid)


main = VideoServer.main


if __name__ == "__main__":
    main()
