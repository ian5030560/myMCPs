"""The ffmpeg operations only the video server uses.

Each takes the context's ``FFmpeg``; running ffmpeg and naming temporary files stay in core.
"""

from __future__ import annotations

from pathlib import Path

from mymcps.core.ffmpeg import FFmpeg


async def extract_frames(ffmpeg: FFmpeg, path: Path, *, times: list[float] | None = None,
                         fps: float | None = None, start: float | None = None,
                         end: float | None = None, max_side: int = 768) -> list[Path]:
    """JPEG frames of ``path``: one at each of ``times``, else ``fps`` frames per second."""
    scale = f"scale='min({max_side},iw)':-2"
    if times:
        out = []
        for t in times:
            dest = ffmpeg.new_path("frame", "jpg")
            await ffmpeg.run("-ss", str(float(t)), "-i", str(path),
                             "-frames:v", "1", "-vf", scale, "-q:v", "3", str(dest))
            out.append(dest)
        return out
    pattern, found = ffmpeg.series("frames", "jpg", 4)
    await ffmpeg.run(*ffmpeg.range_args(start, end), "-i", str(path),
                     "-vf", f"fps={fps or 1},{scale}", "-q:v", "3", str(pattern))
    return found()


async def compress(ffmpeg: FFmpeg, path: Path, *, max_height: int = 480,
                   fps: float | None = None, start: float | None = None,
                   end: float | None = None, mono: bool = False) -> Path:
    """A smaller mp4 of ``path`` (or of its ``start`` to ``end``), sound kept."""
    dest = ffmpeg.new_path("small", "mp4")
    vf = f"scale=-2:'min({max_height},ih)'" + (f",fps={fps}" if fps else "")
    sound = ["-ac", "1"] if mono else []
    await ffmpeg.run(*ffmpeg.range_args(start, end), "-i", str(path), "-vf", vf,
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k", *sound,
                     "-movflags", "+faststart", str(dest))
    return dest
