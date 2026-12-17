"""Running the bundled imageio-ffmpeg binary, for the servers that use it.

Only what every server needs lives here: running ffmpeg, reading what a file is, naming temporary
files. The operations one server uses (cutting audio, taking frames) are in that server.
"""

from __future__ import annotations

import re
import secrets
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import anyio

from .errors import FFmpegError, MissingExtraError


@dataclass
class MediaInfo:
    duration: float
    has_video: bool
    has_audio: bool
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None


_ADDRESS = re.compile(r"^\[[^\]]*@ [0-9a-fA-Fx]+\]\s*")        # "[mp3 @ 0000019c...] "
_OPEN_FAILED = re.compile(r"^Error opening input files?: (.+)$")


def failure_reason(text: str, limit: int = 500) -> str:
    """The cause in ffmpeg's error output, without its noise.

    ffmpeg prefixes lines with a memory address, repeats the file's path and ends with a line
    "Error opening input files: <cause>" when it cannot open the input. That cause is returned
    alone; any other output is cleaned up (addresses and blank lines removed) and shortened
    from the front, because the end is where the error is.
    """
    lines = [_ADDRESS.sub("", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    for line in reversed(lines):
        if found := _OPEN_FAILED.match(line):
            return found[1].strip()
    joined = " | ".join(lines)
    return joined if len(joined) <= limit else "…" + joined[-limit:]


def _codec(line: re.Match | None, kind: str) -> str | None:
    """The codec name in a stream line ("Stream #0:0: Video: h264 (High), ...")."""
    found = line and re.search(rf"{kind}:\s*([^\s,(]+)", line[0])
    return found[1] if found else None


class FFmpeg:
    """The ffmpeg binary that imageio-ffmpeg ships, found the first time it is needed.

    Creating one never fails and imports nothing, so a server can hold one before it knows
    whether imageio-ffmpeg is installed; ``extra`` names the install extra the error points to.
    """

    def __init__(self, *, extra: str, workdir: Path | None = None):
        self._extra = extra
        self._exe: str | None = None
        self._workdir = workdir or Path(tempfile.gettempdir()) / "mymcps" / "work"

    # ── what the servers' own operations are built from ──────────────────
    @property
    def exe(self) -> str:
        """The binary's path; ``MissingExtraError`` when imageio-ffmpeg is not installed."""
        if self._exe is None:
            try:
                import imageio_ffmpeg
            except ImportError as exc:
                raise MissingExtraError(self._extra, "imageio-ffmpeg") from exc
            self._exe = imageio_ffmpeg.get_ffmpeg_exe()
        return self._exe

    @property
    def workdir(self) -> Path:
        return self._workdir

    def new_path(self, stem: str, ext: str) -> Path:
        """A new, unused file name in the work folder (the folder is created if needed)."""
        self._workdir.mkdir(parents=True, exist_ok=True)
        return self._workdir / f"{stem}-{secrets.token_hex(3)}.{ext}"

    def series(self, stem: str, ext: str, digits: int) -> tuple[Path, Callable[[], list[Path]]]:
        """ffmpeg's output pattern for numbered files, and a function that lists what it wrote."""
        self._workdir.mkdir(parents=True, exist_ok=True)
        prefix = f"{stem}-{secrets.token_hex(3)}"
        pattern = self._workdir / f"{prefix}-%0{digits}d.{ext}"
        return pattern, lambda: sorted(self._workdir.glob(f"{prefix}-*.{ext}"))

    @staticmethod
    def range_args(start: float | None, end: float | None) -> list[str]:
        """The options that limit a job to ``start`` .. ``end`` seconds."""
        args: list[str] = []
        if start is not None:
            args += ["-ss", str(float(start))]
        if end is not None:
            args += ["-to", str(float(end))]
        return args

    async def run(self, *args: str, loglevel: str = "error", check: bool = True) -> str:
        """Run ffmpeg and return what it wrote to stderr.

        With ``check`` a non-zero exit raises ``FFmpegError`` with the cause; without it the
        output is returned anyway (ffmpeg exits non-zero when asked only to describe a file).
        """
        cmd = [self.exe, "-hide_banner", "-loglevel", loglevel, "-y", *args]
        result = await anyio.run_process(cmd, check=False)
        text = result.stderr.decode(errors="replace")
        if check and result.returncode != 0:
            raise FFmpegError(f"ffmpeg failed ({result.returncode}): {failure_reason(text)}")
        return text

    # ── operations ───────────────────────────────────────────────────────
    async def probe(self, path: Path) -> MediaInfo:
        # imageio-ffmpeg ships no ffprobe; `ffmpeg -i` prints the info and exits non-zero.
        text = await self.run("-i", str(path), loglevel="info", check=False)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if not m:
            raise FFmpegError(f"Could not read media info: {failure_reason(text)}")
        duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
        video = re.search(r"Stream #.*Video:.*?(\d{2,5})x(\d{2,5})", text)
        video_line = re.search(r"Stream #.*Video:.*", text)
        audio_line = re.search(r"Stream #.*Audio:.*", text)
        rate = video_line and re.search(r"([\d.]+) fps", video_line[0])
        return MediaInfo(
            duration=duration,
            has_video=bool(re.search(r"Stream #.*Video:", text)),
            has_audio=bool(re.search(r"Stream #.*Audio:", text)),
            width=int(video[1]) if video else None,
            height=int(video[2]) if video else None,
            fps=float(rate[1]) if rate else None,
            video_codec=_codec(video_line, "Video"),
            audio_codec=_codec(audio_line, "Audio"),
        )
