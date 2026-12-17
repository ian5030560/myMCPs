import subprocess
import sys

import pytest

from mymcps.core.errors import FFmpegError, MissingExtraError
from mymcps.core.ffmpeg import FFmpeg, failure_reason

pytestmark_ffmpeg = pytest.mark.ffmpeg


@pytest.fixture(scope="module")
def ff(tmp_path_factory):
    return FFmpeg(extra="video", workdir=tmp_path_factory.mktemp("work"))


@pytest.fixture(scope="module")
def clip(ff, tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "clip.mp4"
    subprocess.run(
        [ff.exe, "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=duration=4:size=320x240:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        check=True)
    return path


@pytest.mark.ffmpeg
async def test_probe(ff, clip):
    info = await ff.probe(clip)
    assert 3.5 < info.duration < 4.5
    assert info.has_video and info.has_audio and (info.width, info.height) == (320, 240)


@pytest.mark.ffmpeg
async def test_probe_not_media(ff, tmp_path):
    bad = tmp_path / "x.mp4"
    bad.write_bytes(b"not media")
    with pytest.raises(FFmpegError) as raised:
        await ff.probe(bad)
    assert str(raised.value) == (
        "Could not read media info: Invalid data found when processing input")


OPEN_FAILED = (
    "[mp3 @ 0000019cf9446540] Format mp3 detected only with low score of 1, misdetection "
    "possible!\n"
    "[mp3 @ 0000019cf9446540] Failed to find two consecutive MPEG audio frames.\n"
    "[in#0 @ 0000019cf9446140] Error opening input: Invalid data found when processing input\n"
    "\n\nError opening input file C:/Users/x/bad.mp3.\n\n\n"
    "Error opening input files: Invalid data found when processing input\n")


def test_an_open_failure_is_reduced_to_its_cause():
    assert failure_reason(OPEN_FAILED) == "Invalid data found when processing input"
    assert failure_reason("Error opening input files: No such file or directory\n") == (
        "No such file or directory")


def test_other_output_loses_addresses_and_blank_lines():
    assert failure_reason("[aac @ 0x1f] first\n\n\nplain line\n") == "first | plain line"


def test_a_long_output_keeps_its_end():
    reason = failure_reason("a" * 400 + "\n" + "b" * 400, limit=100)
    assert len(reason) <= 101 and reason.startswith("…") and reason.endswith("b" * 99)


def test_empty_output_gives_an_empty_reason():
    assert failure_reason("") == ""


def test_a_range_becomes_ffmpeg_options(ff):
    assert ff.range_args(None, None) == []
    assert ff.range_args(1, None) == ["-ss", "1.0"]
    assert ff.range_args(1.5, 3) == ["-ss", "1.5", "-to", "3.0"]


def test_a_series_names_its_files_and_finds_them_again(ff):
    pattern, found = ff.series("part", "mp3", 3)
    assert pattern.parent == ff.workdir and pattern.name.endswith("-%03d.mp3")
    assert found() == []
    first = pattern.parent / pattern.name.replace("%03d", "000")
    first.write_bytes(b"x")
    assert found() == [first]


@pytest.mark.ffmpeg
async def test_a_failing_run_raises_with_the_cause(ff, tmp_path):
    with pytest.raises(FFmpegError, match="ffmpeg failed"):
        await ff.run("-i", str(tmp_path / "missing.mp3"), str(tmp_path / "out.mp3"))


@pytest.mark.ffmpeg
async def test_a_run_that_is_not_checked_returns_the_output_anyway(ff, clip):
    text = await ff.run("-i", str(clip), loglevel="info", check=False)
    assert "Duration:" in text


def test_creating_it_does_not_look_for_the_binary(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)        # makes the import fail
    ff = FFmpeg(extra="audio", workdir=tmp_path)
    with pytest.raises(MissingExtraError, match=r"mymcps\[audio\]"):
        _ = ff.exe
