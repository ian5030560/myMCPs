"""The ffmpeg operations only the audio server uses.

Each takes the context's ``FFmpeg``; running ffmpeg and naming temporary files stay in core.
"""

from __future__ import annotations

import re
from pathlib import Path

from mymcps.core.ffmpeg import FFmpeg


async def extract_audio(ffmpeg: FFmpeg, path: Path, *, start: float | None = None,
                        end: float | None = None, fmt: str = "mp3", bitrate: str = "64k",
                        sample_rate: int | None = None) -> Path:
    """Mono audio of ``path`` (or of its ``start`` to ``end``), without any picture."""
    dest = ffmpeg.new_path("audio", fmt)
    rate = ["-ar", str(sample_rate)] if sample_rate else []
    await ffmpeg.run(*ffmpeg.range_args(start, end), "-i", str(path), "-vn",
                     "-ac", "1", *rate, "-b:a", bitrate, str(dest))
    return dest


async def split_at(ffmpeg: FFmpeg, path: Path, times: list[float]) -> list[Path]:
    """Cut ``path`` at the given times (seconds, increasing) without re-encoding.

    Returns ``len(times) + 1`` files that follow each other with no gap and no overlap.
    """
    ext = path.suffix.lstrip(".") or "mp3"
    pattern, found = ffmpeg.series("part", ext, 3)
    await ffmpeg.run("-i", str(path), "-f", "segment",
                     "-segment_times", ",".join(f"{t:.3f}" for t in times),
                     "-c", "copy", "-reset_timestamps", "1", str(pattern))
    return found()


async def detect_silences(ffmpeg: FFmpeg, path: Path, *, noise_db: float = -35.0,
                          min_duration: float = 0.3) -> list[tuple[float, float]]:
    """``(start, end)`` of each silence in seconds, found with ffmpeg's silencedetect.

    A silence that runs to the end of the file has an end of infinity.
    """
    text = await ffmpeg.run(
        "-nostats", "-i", str(path), "-af", f"silencedetect=noise={noise_db}dB:d={min_duration}",
        "-f", "null", "-", loglevel="info")
    silences: list[tuple[float, float]] = []
    start: float | None = None
    for kind, value in re.findall(r"silence_(start|end): (-?\d+(?:\.\d+)?)", text):
        if kind == "start":
            start = float(value)
        elif start is not None:
            silences.append((start, float(value)))
            start = None
    if start is not None:
        silences.append((start, float("inf")))
    return silences
