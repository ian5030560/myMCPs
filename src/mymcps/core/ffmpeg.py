"""ffmpeg helpers shared by the video and audio servers (bundled imageio-ffmpeg binary)."""

from __future__ import annotations

import re
import secrets
import tempfile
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
    def __init__(self, exe: str | Path, workdir: Path | None = None):
        self._exe = str(exe)
        self._workdir = workdir or Path(tempfile.gettempdir()) / "mymcps" / "work"

    @classmethod
    def bundled(cls, workdir: Path | None = None, extra: str = "video") -> FFmpeg:
        """The bundled binary; ``extra`` names the install extra the error points to."""
        try:
            import imageio_ffmpeg
        except ImportError as exc:
            raise MissingExtraError(extra, "imageio-ffmpeg") from exc
        return cls(imageio_ffmpeg.get_ffmpeg_exe(), workdir)

    # ── helpers ──────────────────────────────────────────────────────────
    @staticmethod
    def parse_timestamp(value: float | int | str) -> float:
        """Seconds as a number, or ``[HH:]MM:SS[.ms]`` string -> seconds."""
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip()
        try:
            return float(text)
        except ValueError:
            pass
        parts = text.split(":")
        if not 2 <= len(parts) <= 3:
            raise FFmpegError(f"Invalid timestamp: {value!r}")
        try:
            nums = [float(p) for p in parts]
        except ValueError as exc:
            raise FFmpegError(f"Invalid timestamp: {value!r}") from exc
        seconds = 0.0
        for n in nums:
            seconds = seconds * 60 + n
        return seconds

    def _new_path(self, stem: str, ext: str) -> Path:
        self._workdir.mkdir(parents=True, exist_ok=True)
        return self._workdir / f"{stem}-{secrets.token_hex(3)}.{ext}"

    async def _run(self, *args: str) -> str:
        cmd = [self._exe, "-hide_banner", "-loglevel", "error", "-y", *args]
        result = await anyio.run_process(cmd, check=False)
        if result.returncode != 0:
            reason = failure_reason(result.stderr.decode(errors="replace"))
            raise FFmpegError(f"ffmpeg failed ({result.returncode}): {reason}")
        return result.stderr.decode(errors="replace")

    def _range(self, start, end) -> list[str]:
        args: list[str] = []
        if start is not None:
            args += ["-ss", str(self.parse_timestamp(start))]
        if end is not None:
            args += ["-to", str(self.parse_timestamp(end))]
        return args

    # ── operations ───────────────────────────────────────────────────────
    async def probe(self, path: Path) -> MediaInfo:
        # imageio-ffmpeg ships no ffprobe; `ffmpeg -i` prints the info and exits non-zero.
        result = await anyio.run_process([self._exe, "-hide_banner", "-i", str(path)], check=False)
        text = result.stderr.decode(errors="replace")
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

    async def extract_frames(self, path: Path, *, times: list | None = None,
                             fps: float | None = None, start=None, end=None,
                             max_side: int = 768) -> list[Path]:
        scale = f"scale='min({max_side},iw)':-2"
        if times:
            out = []
            for t in times:
                dest = self._new_path("frame", "jpg")
                await self._run("-ss", str(self.parse_timestamp(t)), "-i", str(path),
                                "-frames:v", "1", "-vf", scale, "-q:v", "3", str(dest))
                out.append(dest)
            return out
        self._workdir.mkdir(parents=True, exist_ok=True)
        prefix = f"frames-{secrets.token_hex(3)}"
        pattern = self._workdir / f"{prefix}-%04d.jpg"
        vf = f"fps={fps or 1},{scale}"
        await self._run(*self._range(start, end), "-i", str(path), "-vf", vf,
                        "-q:v", "3", str(pattern))
        return sorted(self._workdir.glob(f"{prefix}-*.jpg"))

    async def extract_audio(self, path: Path, *, start=None, end=None, fmt: str = "mp3",
                            bitrate: str = "64k", sample_rate: int | None = None) -> Path:
        dest = self._new_path("audio", fmt)
        rate = ["-ar", str(sample_rate)] if sample_rate else []
        await self._run(*self._range(start, end), "-i", str(path), "-vn",
                        "-ac", "1", *rate, "-b:a", bitrate, str(dest))
        return dest

    async def cut(self, path: Path, start, end) -> Path:
        dest = self._new_path("cut", path.suffix.lstrip(".") or "mp4")
        await self._run(*self._range(start, end), "-i", str(path), str(dest))
        return dest

    async def split(self, path: Path, segment_seconds: float) -> list[Path]:
        return await self._segment(path, "seg", "-segment_time", str(segment_seconds))

    async def split_at(self, path: Path, times: list[float]) -> list[Path]:
        """Cut ``path`` at the given times (seconds, increasing) without re-encoding.

        Returns ``len(times) + 1`` files that follow each other with no gap and no overlap.
        """
        return await self._segment(path, "part", "-segment_times",
                                   ",".join(f"{t:.3f}" for t in times))

    async def _segment(self, path: Path, prefix: str, *cut: str) -> list[Path]:
        """Copy ``path`` into numbered files, cut where the ``-segment_*`` option says."""
        ext = path.suffix.lstrip(".") or "mp3"
        self._workdir.mkdir(parents=True, exist_ok=True)
        prefix = f"{prefix}-{secrets.token_hex(3)}"
        pattern = self._workdir / f"{prefix}-%03d.{ext}"
        await self._run("-i", str(path), "-f", "segment", *cut,
                        "-c", "copy", "-reset_timestamps", "1", str(pattern))
        return sorted(self._workdir.glob(f"{prefix}-*.{ext}"))

    async def detect_silences(self, path: Path, *, noise_db: float = -35.0,
                              min_duration: float = 0.3) -> list[tuple[float, float]]:
        """``(start, end)`` of each silence in seconds, found with ffmpeg's silencedetect.

        A silence that runs to the end of the file has an end of infinity.
        """
        result = await anyio.run_process(
            [self._exe, "-hide_banner", "-nostats", "-i", str(path), "-af",
             f"silencedetect=noise={noise_db}dB:d={min_duration}", "-f", "null", "-"],
            check=False)
        text = result.stderr.decode(errors="replace")
        if result.returncode != 0:
            raise FFmpegError(f"ffmpeg failed ({result.returncode}): {failure_reason(text)}")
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

    async def compress(self, path: Path, *, max_height: int = 480, fps: float | None = None,
                       start=None, end=None, mono: bool = False) -> Path:
        """A smaller mp4 of ``path`` (or of its ``start`` to ``end``), sound kept."""
        dest = self._new_path("small", "mp4")
        vf = f"scale=-2:'min({max_height},ih)'" + (f",fps={fps}" if fps else "")
        sound = ["-ac", "1"] if mono else []
        await self._run(*self._range(start, end), "-i", str(path), "-vf", vf,
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k", *sound,
                        "-movflags", "+faststart", str(dest))
        return dest
