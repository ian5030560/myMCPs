import base64
import tempfile
from pathlib import Path

import pytest
from mcp import Client

from conftest import VIDEO_MODELS, completion_response
from mymcps.core.config import ModelSpec
from mymcps.video import limits
from mymcps.video.server import VideoServer

pytestmark = pytest.mark.ffmpeg


async def watch(server, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool("watch_video", args)


def text_of(result):
    return result.content[0].text


def sent(fake_litellm, call=0):
    """The (text, video bytes, file part) of the message a model call carried."""
    content = fake_litellm.calls[call][1]["messages"][0]["content"]
    part = content[1]["file"]
    data = base64.b64decode(part["file_data"].split(",", 1)[1])
    return content[0]["text"], data, part


@pytest.fixture
def probe(ffmpeg, tmp_path):
    """What ffmpeg says about the bytes that were sent."""
    async def inspect(data: bytes):
        path = tmp_path / "sent.mp4"
        path.write_bytes(data)
        return await ffmpeg.probe(path)
    return inspect


def server_for(make_ctx, ffmpeg, model):
    return VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg,
                                sections={"video": {"watch_model": model}}))


async def test_the_whole_untouched_video_is_sent_as_it_is_with_the_question(
        server, clip, fake_litellm):
    fake_litellm.response = completion_response("A test pattern.")
    result = await watch(server, source=str(clip), prompt="What is it?")
    assert not result.is_error and text_of(result) == "A test pattern."
    question, data, part = sent(fake_litellm)
    assert question == "What is it?" and data == clip.read_bytes()
    assert part["file_data"].startswith("data:video/mp4;base64,")
    assert part["format"] == "video/mp4"
    assert [name for name, _ in fake_litellm.calls] == ["acompletion"]


async def test_a_range_is_cut_and_re_encoded_with_the_sound_kept(
        server, clip, fake_litellm, probe):
    fake_litellm.response = completion_response("ok")
    await watch(server, source=str(clip), prompt="?", start=2, end=5)
    _, data, _ = sent(fake_litellm)
    info = await probe(data)
    assert info.duration == pytest.approx(3, abs=0.4)
    assert info.has_video and info.has_audio and info.audio_codec == "aac"
    assert data != clip.read_bytes()


async def test_only_a_start_runs_to_the_end(server, clip, fake_litellm, probe):
    fake_litellm.response = completion_response("ok")
    await watch(server, source=str(clip), prompt="?", start="00:02")
    assert (await probe(sent(fake_litellm)[1])).duration == pytest.approx(4, abs=0.4)


async def test_a_re_encoded_video_is_at_most_720_pixels_high(
        server, make_clip, fake_litellm, probe):
    tall = make_clip("tall.mp4", 3, size="1280x960")
    fake_litellm.response = completion_response("ok")
    await watch(server, source=str(tall), prompt="?", start=1)
    assert (await probe(sent(fake_litellm)[1])).height == 720


async def test_a_video_over_the_inline_limit_is_re_encoded_to_fit(
        make_ctx, ffmpeg, run_ffmpeg, tmp_path, fake_litellm, probe, monkeypatch):
    heavy = tmp_path / "media" / "heavy.mp4"
    heavy.parent.mkdir()
    run_ffmpeg("-f", "lavfi", "-i", "testsrc=duration=4:size=640x360:rate=10,noise=alls=40:allf=t",
               "-c:v", "libx264", "-crf", "2", "-pix_fmt", "yuv420p", str(heavy))
    assert heavy.stat().st_size > 1_000_000                  # noise makes it hard to compress
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(inline_bytes=1_000_000))
    fake_litellm.response = completion_response("ok")
    server = server_for(make_ctx, ffmpeg, "gemini/gemini-2.5-flash")
    result = await watch(server, source=str(heavy), prompt="?")
    assert not result.is_error
    data = sent(fake_litellm)[1]
    assert len(data) <= 1_000_000 and (await probe(data)).duration == pytest.approx(4, abs=0.4)


async def test_a_vendor_that_is_not_in_the_table_is_sent_the_video_whatever_its_size(
        make_ctx, ffmpeg, clip, fake_litellm):
    fake_litellm.response = completion_response("ok")
    server = server_for(make_ctx, ffmpeg, "hosted_vllm/qwen-vl")
    await watch(server, source=str(clip), prompt="?")
    assert sent(fake_litellm)[1] == clip.read_bytes()


async def test_a_model_known_not_to_read_video_is_refused_at_once(
        make_ctx, ffmpeg, clip, fake_litellm):
    server = server_for(make_ctx, ffmpeg, "gpt-4o")
    result = await watch(server, source=str(clip), prompt="?")
    message = text_of(result)
    assert result.is_error and "gpt-4o" in message
    assert "extract_frames" in message and "watch_model" in message
    assert fake_litellm.calls == []


async def test_a_model_the_table_does_not_know_is_tried(make_ctx, ffmpeg, clip, fake_litellm):
    fake_litellm.response = completion_response("seen")
    server = server_for(make_ctx, ffmpeg, "hosted_vllm/brand-new")
    result = await watch(server, source=str(clip), prompt="?")
    assert text_of(result) == "seen" and len(fake_litellm.calls) == 1


async def test_the_model_argument_overrides_the_configured_model(server, clip, fake_litellm):
    fake_litellm.response = completion_response("ok")
    await watch(server, source=str(clip), prompt="?", model="gemini/other-model")
    assert fake_litellm.calls[0][1]["model"] == "gemini/other-model"


async def test_without_a_watch_model_the_error_names_the_setting(bare_server, clip):
    result = await watch(bare_server, source=str(clip), prompt="?")
    assert result.is_error and "watch_model" in text_of(result)


@pytest.mark.parametrize("args", [{"start": 99}, {"start": 4, "end": 2}, {"start": -1}])
async def test_a_bad_range_fails_before_any_model_call(server, clip, fake_litellm, args):
    result = await watch(server, source=str(clip), prompt="?", **args)
    assert result.is_error and fake_litellm.calls == []


async def test_audio_only_input_fails_before_any_model_call(server, tone, fake_litellm):
    result = await watch(server, source=str(tone), prompt="?")
    assert result.is_error and "no video stream" in text_of(result) and fake_litellm.calls == []


async def test_an_unreadable_file_fails_before_any_model_call(server, tmp_path, fake_litellm):
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"nothing")
    result = await watch(server, source=str(junk), prompt="?")
    assert result.is_error and fake_litellm.calls == []


async def test_a_url_that_is_a_web_page_says_to_download_the_video(serve_url, fake_litellm):
    server = serve_url(b"<html></html>", "text/html",
                       sections={"video": {"watch_model": "gemini/gemini-2.5-flash"}})
    result = await watch(server, source="https://www.youtube.com/watch?v=x", prompt="?")
    assert result.is_error and "download" in text_of(result).lower()
    assert fake_litellm.calls == []


class RateLimitError(Exception):
    pass


async def test_a_rate_limit_is_reported_with_the_wait_and_not_retried(
        server, clip, fake_litellm):
    fake_litellm.raises = RateLimitError("Please retry in 12s")
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and "Rate limit" in text_of(result)
    assert len(fake_litellm.calls) == 1


async def test_an_empty_answer_is_an_error(server, clip, fake_litellm):
    fake_litellm.response = completion_response("")
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and "empty answer" in text_of(result)


async def test_nothing_is_left_behind(server, clip, tone, fake_litellm, workdir):
    fake_litellm.response = completion_response("ok")
    await watch(server, source=str(clip), prompt="?", start=1)
    await watch(server, source=str(clip), prompt="?")
    fake_litellm.raises = RuntimeError("boom")
    await watch(server, source=str(clip), prompt="?", end=3)
    await watch(server, source=str(tone), prompt="?")
    assert not workdir.exists() or list(workdir.iterdir()) == []


@pytest.mark.parametrize("args", [{"start": 500}, {"start": 3, "end": 1}])
async def test_a_downloaded_copy_is_removed_when_the_check_fails(
        serve_url, clip, fake_litellm, args):
    before = set(Path(tempfile.gettempdir()).glob("mymcps-dl-*"))
    server = serve_url(clip.read_bytes(), "video/mp4", sections={"video": VIDEO_MODELS})
    result = await watch(server, source="https://example.test/clip.mp4", prompt="?", **args)
    assert result.is_error and fake_litellm.calls == []
    assert set(Path(tempfile.gettempdir()).glob("mymcps-dl-*")) == before


async def test_a_downloaded_copy_is_removed_when_the_video_is_unreadable(
        serve_url, fake_litellm):
    before = set(Path(tempfile.gettempdir()).glob("mymcps-dl-*"))
    server = serve_url(b"<html></html>", "text/html", sections={"video": VIDEO_MODELS})
    result = await watch(server, source="https://example.test/page", prompt="?")
    assert result.is_error and "download" in text_of(result).lower()
    assert fake_litellm.calls == []
    assert set(Path(tempfile.gettempdir()).glob("mymcps-dl-*")) == before


async def test_a_downloaded_copy_is_removed_when_the_video_is_too_long(
        serve_url, clip, fake_litellm, monkeypatch):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(max_seconds=4))
    before = set(Path(tempfile.gettempdir()).glob("mymcps-dl-*"))
    server = serve_url(clip.read_bytes(), "video/mp4", sections={"video": VIDEO_MODELS})
    result = await watch(server, source="https://example.test/clip.mp4", prompt="?")
    assert result.is_error and "`extract_frames`" in text_of(result) and fake_litellm.calls == []
    assert set(Path(tempfile.gettempdir()).glob("mymcps-dl-*")) == before


async def test_list_models_says_which_models_read_video(make_ctx, ffmpeg):
    ctx = make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg, sections={"video": {}})
    ctx.settings.models["flash"] = ModelSpec(model="gemini/gemini-2.5-flash")
    server = VideoServer(ctx)
    async with Client(server.mcp) as client:
        result = await client.call_tool("list_models", {})
    flash = next(m for m in result.structured_content["models"] if m["alias"] == "flash")
    assert "video_input" in flash["abilities"]


async def test_list_models_shows_abilities_of_a_watch_model_given_as_a_plain_string(
        make_ctx, ffmpeg):
    ctx = make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg,
                   sections={"video": {"watch_model": "gemini/gemini-2.5-flash"}})
    async with Client(VideoServer(ctx).mcp) as client:
        result = await client.call_tool("list_models", {})
    watch = next(p for p in result.structured_content["purposes"] if p["purpose"] == "watch")
    assert "video_input" in watch["abilities"]


def test_the_startup_check_warns_only_about_models_known_not_to_read_video(make_ctx):
    def warnings(model):
        ctx = make_ctx(server=VideoServer.spec, sections={"video": {"watch_model": model}})
        return ctx.models.check_purposes()

    assert warnings("gemini/gemini-2.5-flash") == []
    assert warnings("hosted_vllm/brand-new") == []
    [warning] = warnings("gpt-4o")
    assert "watch_model" in warning and "reads video" in warning
