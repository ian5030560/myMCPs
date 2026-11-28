import tempfile
from pathlib import Path

import pytest
from mcp import Client

pytestmark = pytest.mark.ffmpeg


async def call(server, tool, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool(tool, args)


def text_of(result):
    return result.content[0].text


async def test_video_info_reports_what_the_file_is(bare_server, clip):
    result = await call(bare_server, "video_info", source=str(clip))
    assert not result.is_error
    info = result.structured_content
    assert info["duration_seconds"] == pytest.approx(6, abs=0.3)
    assert (info["width"], info["height"]) == (64, 48)
    assert info["fps"] == pytest.approx(5)
    assert info["video_codec"] == "h264"
    assert info["audio_codec"] == "aac"
    assert info["has_audio"] is True
    assert info["size_bytes"] == clip.stat().st_size


async def test_a_video_without_sound_says_so(bare_server, silent_clip):
    info = (await call(bare_server, "video_info", source=str(silent_clip))).structured_content
    assert info["has_audio"] is False and info["audio_codec"] is None


async def test_video_info_works_with_no_model_configured(bare_server, clip, fake_litellm):
    result = await call(bare_server, "video_info", source=str(clip))
    assert not result.is_error and fake_litellm.calls == []


async def test_video_info_reads_a_url(serve_url, clip):
    server = serve_url(clip.read_bytes(), "video/mp4")
    result = await call(server, "video_info", source="https://example.test/clip.mp4")
    assert not result.is_error and result.structured_content["width"] == 64


async def test_a_url_that_serves_a_web_page_says_to_download_the_video_first(serve_url):
    server = serve_url(b"<html><body>watch</body></html>", "text/html")
    result = await call(server, "video_info", source="https://www.youtube.com/watch?v=abc")
    assert result.is_error
    message = text_of(result)
    assert "does not serve a video file" in message and "download" in message.lower()


async def test_audio_only_input_has_no_video_stream(bare_server, tone):
    result = await call(bare_server, "video_info", source=str(tone))
    assert result.is_error and "no video stream" in text_of(result)


async def test_an_unreadable_file_fails_clearly(bare_server, tmp_path):
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"not a video at all")
    result = await call(bare_server, "video_info", source=str(junk))
    assert result.is_error and "junk.mp4" in text_of(result)


async def test_a_missing_file_fails_clearly(bare_server, tmp_path):
    result = await call(bare_server, "video_info", source=str(tmp_path / "nope.mp4"))
    assert result.is_error and "not found" in text_of(result).lower()


async def test_nothing_is_left_behind(bare_server, clip, tone, workdir):
    await call(bare_server, "video_info", source=str(clip))
    await call(bare_server, "video_info", source=str(tone))
    assert not workdir.exists() or list(workdir.iterdir()) == []


async def test_a_downloaded_copy_is_removed(serve_url, clip):
    before = set(Path(tempfile.gettempdir()).glob("mymcps-dl-*"))
    server = serve_url(clip.read_bytes(), "video/mp4")
    await call(server, "video_info", source="https://example.test/clip.mp4")
    assert set(Path(tempfile.gettempdir()).glob("mymcps-dl-*")) == before


async def test_media_info_reports_codecs_and_frame_rate(ffmpeg, clip):
    info = await ffmpeg.probe(clip)
    assert (info.video_codec, info.audio_codec) == ("h264", "aac")
    assert info.fps == pytest.approx(5)
