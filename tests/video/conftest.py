"""Fixtures shared by the video tests: real ffmpeg, generated videos, a video server."""

import subprocess

import httpx
import pytest

from mymcps.core.ffmpeg import FFmpeg
from mymcps.core.inputs import InputResolver
from mymcps.video.server import VideoServer


@pytest.fixture
def ffmpeg(tmp_path):
    return FFmpeg(extra="video", workdir=tmp_path / "work")


@pytest.fixture
def workdir(tmp_path):
    """Where the context's ffmpeg keeps its temporary files; must be empty after every call."""
    return tmp_path / "work"


@pytest.fixture
def server(make_ctx, ffmpeg):
    return VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg))


@pytest.fixture
def bare_server(make_ctx, ffmpeg):
    """A video server with no model configured."""
    return VideoServer(make_ctx(server=VideoServer.spec, sections={}, ffmpeg=ffmpeg))


@pytest.fixture
def run_ffmpeg(ffmpeg):
    def run(*args):
        return subprocess.run([ffmpeg.exe, "-hide_banner", "-loglevel", "error", "-y", *args],
                              check=True, capture_output=True, text=True)
    return run


def _video(run_ffmpeg, path, seconds, *, sound, size="64x48", rate=5):
    path.parent.mkdir(exist_ok=True)
    args = ["-f", "lavfi", "-i", f"testsrc=duration={seconds}:size={size}:rate={rate}"]
    if sound:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac"]
    run_ffmpeg(*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-shortest", str(path))
    return path


@pytest.fixture
def make_clip(run_ffmpeg, tmp_path):
    """``make_clip("name.mp4", seconds, sound=True, size="64x48")`` -> a generated video."""
    def make(name, seconds, *, sound=True, size="64x48", rate=5):
        return _video(run_ffmpeg, tmp_path / "media" / name, seconds,
                      sound=sound, size=size, rate=rate)
    return make


@pytest.fixture
def clip(make_clip):
    """A 6 second 64x48 video at 5 fps with a tone."""
    return make_clip("clip.mp4", 6)


@pytest.fixture
def silent_clip(make_clip):
    """The same without any sound."""
    return make_clip("silent.mp4", 6, sound=False)


@pytest.fixture
def tone(run_ffmpeg, tmp_path):
    """Audio only: not a video."""
    path = tmp_path / "media" / "tone.wav"
    path.parent.mkdir(exist_ok=True)
    run_ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=3", str(path))
    return path


@pytest.fixture
def serve_url(make_ctx, ffmpeg, downloads):
    """``serve_url(content, content_type, sections=...)`` -> a video server whose downloads
    answer with ``content`` whatever the URL."""
    def build(content: bytes, content_type: str, sections=None):
        def handler(request):
            return httpx.Response(200, content=content, headers={"content-type": content_type})

        ctx = make_ctx(server=VideoServer.spec, sections={} if sections is None else sections,
                       ffmpeg=ffmpeg)
        ctx.inputs = InputResolver(ctx.settings, lambda **kw: httpx.AsyncClient(
            transport=httpx.MockTransport(handler), **kw), download_dir=downloads)
        return VideoServer(ctx)
    return build
