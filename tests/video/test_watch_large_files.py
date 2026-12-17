from types import SimpleNamespace

import pytest
from mcp import Client

from conftest import completion_response
from mymcps.core import questions
from mymcps.video import limits
from mymcps.video.server import VideoServer

pytestmark = pytest.mark.ffmpeg


async def watch(server, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool("watch_video", args)


def text_of(result):
    return result.content[0].text


def names(fake_litellm):
    return [name for name, _ in fake_litellm.calls]


UPLOADED = SimpleNamespace(id="files/abc123")
PROCESSING = SimpleNamespace(id="files/abc123", status="uploaded", status_details=None)
ACTIVE = SimpleNamespace(id="files/abc123", status="processed", status_details=None)
FAILED = SimpleNamespace(id="files/abc123", status="error", status_details="bad codec")


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []

    async def pause(seconds):
        waits.append(seconds)

    monkeypatch.setattr(questions, "_pause", pause)
    return waits


@pytest.fixture
def tiny_inline(monkeypatch):
    """Gemini takes 1 kB inline, so even a short clip goes through the Files API."""
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(
        inline_bytes=1000, files_api=True, max_bytes=2_000_000_000, max_seconds=3 * 3600))


async def test_a_video_over_the_inline_limit_is_uploaded_then_asked_then_deleted(
        server, clip, fake_litellm, tiny_inline, probe_bytes):
    fake_litellm.queue = [UPLOADED, ACTIVE, completion_response("A pattern."), {"deleted": True}]
    result = await watch(server, source=str(clip), prompt="What is it?")
    assert not result.is_error and text_of(result) == "A pattern."
    assert names(fake_litellm) == [
        "acreate_file", "afile_retrieve", "acompletion", "afile_delete"]
    content = fake_litellm.calls[2][1]["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "What is it?"}
    assert content[1] == {"type": "file",
                          "file": {"file_id": "files/abc123", "format": "video/mp4"}}
    deleted = fake_litellm.calls[3][1]
    assert deleted["file_id"] == "files/abc123" and deleted["custom_llm_provider"] == "gemini"
    assert (await probe_bytes(fake_litellm.uploads[0])).has_video


async def test_the_question_waits_until_the_file_is_active(
        server, clip, fake_litellm, tiny_inline, no_waiting):
    fake_litellm.queue = [UPLOADED, PROCESSING, PROCESSING, ACTIVE,
                          completion_response("ok"), {"deleted": True}]
    result = await watch(server, source=str(clip), prompt="?")
    assert not result.is_error
    assert names(fake_litellm) == ["acreate_file", "afile_retrieve", "afile_retrieve",
                                   "afile_retrieve", "acompletion", "afile_delete"]
    assert no_waiting == [2.0, 2.0]                  # a poll every two seconds
    assert fake_litellm.calls[1][1]["file_id"] == "files/abc123"


async def test_a_file_the_vendor_could_not_process_is_an_error_and_is_deleted(
        server, clip, fake_litellm, tiny_inline):
    fake_litellm.queue = [UPLOADED, PROCESSING, FAILED, {"deleted": True}]
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and "bad codec" in text_of(result)
    assert names(fake_litellm) == ["acreate_file", "afile_retrieve", "afile_retrieve",
                                   "afile_delete"]


async def test_a_file_that_never_becomes_active_gives_up_and_is_deleted(
        server, clip, fake_litellm, tiny_inline, monkeypatch):
    monkeypatch.setattr(questions, "ACTIVE_TIMEOUT", 6.0)
    fake_litellm.queue = [UPLOADED, PROCESSING, PROCESSING, PROCESSING, PROCESSING,
                          {"deleted": True}]
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and "not ready" in text_of(result) and "start" in text_of(result)
    assert names(fake_litellm)[-1] == "afile_delete" and "acompletion" not in names(fake_litellm)


async def test_the_upload_is_deleted_when_the_question_fails(
        server, clip, fake_litellm, tiny_inline):
    fake_litellm.queue = [UPLOADED, ACTIVE, RuntimeError("boom"), {"deleted": True}]
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and "boom" in text_of(result)
    assert names(fake_litellm)[-1] == "afile_delete"


async def test_a_failed_delete_does_not_lose_the_answer(
        server, clip, fake_litellm, tiny_inline):
    fake_litellm.queue = [UPLOADED, ACTIVE, completion_response("fine"), RuntimeError("gone")]
    result = await watch(server, source=str(clip), prompt="?")
    assert not result.is_error and text_of(result) == "fine"


async def test_a_failed_upload_deletes_nothing(server, clip, fake_litellm, tiny_inline):
    fake_litellm.queue = [RuntimeError("no space")]
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and names(fake_litellm) == ["acreate_file"]


async def test_a_vendor_without_a_files_api_gets_the_video_inline_whatever_its_size(
        make_ctx, ffmpeg, clip, fake_litellm, monkeypatch):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(inline_bytes=500))
    fake_litellm.response = completion_response("the vendor decides")
    server = VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg))
    result = await watch(server, source=str(clip), prompt="?")
    assert text_of(result) == "the vendor decides" and names(fake_litellm) == ["acompletion"]


async def test_a_video_over_the_largest_file_the_files_api_takes_is_refused(
        server, clip, fake_litellm, monkeypatch):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(
        inline_bytes=1000, files_api=True, max_bytes=2000))
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and "`extract_frames`" in text_of(result) and fake_litellm.calls == []


async def test_a_video_longer_than_one_request_takes_fails_with_two_ways_forward(
        server, clip, fake_litellm, monkeypatch):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(max_seconds=4))
    result = await watch(server, source=str(clip), prompt="?")
    message = text_of(result)
    assert result.is_error and fake_litellm.calls == []
    assert "`start` and `end`" in message and "`extract_frames`" in message
    assert "never splits" in message


class ContextWindowExceededError(Exception):
    pass


PROVIDER_SAYS = ("GeminiException - The input token count exceeds the maximum number of tokens "
                 "allowed (1048576); input token count: 1073998.")


async def test_gemini_has_no_length_cap_of_its_own():
    assert limits.limits_for("gemini").max_seconds is None


async def test_a_video_the_provider_finds_too_long_keeps_its_words_and_gets_two_ways_forward(
        server, clip, fake_litellm):
    fake_litellm.raises = ContextWindowExceededError(PROVIDER_SAYS)
    result = await watch(server, source=str(clip), prompt="?")
    message = text_of(result)
    assert result.is_error and "input token count: 1073998" in message
    assert "`start` and `end`" in message and "`extract_frames`" in message
    assert "never splits" in message


async def test_an_upload_is_still_deleted_when_the_provider_finds_the_video_too_long(
        server, clip, fake_litellm, tiny_inline):
    fake_litellm.queue = [UPLOADED, ACTIVE, ContextWindowExceededError(PROVIDER_SAYS),
                          {"deleted": True}]
    result = await watch(server, source=str(clip), prompt="?")
    assert result.is_error and "`extract_frames`" in text_of(result)
    assert names(fake_litellm)[-1] == "afile_delete"


async def test_only_the_range_counts_towards_the_longest_video(
        server, clip, fake_litellm, monkeypatch):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(max_seconds=4))
    fake_litellm.response = completion_response("ok")
    result = await watch(server, source=str(clip), prompt="?", start=3)
    assert not result.is_error


async def test_a_vendor_that_is_not_in_the_table_is_never_refused_for_length_or_size(
        make_ctx, ffmpeg, clip, fake_litellm):
    fake_litellm.response = completion_response("ok")
    server = VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg,
                                  sections={"video": {"watch_model": "hosted_vllm/new"}}))
    assert not (await watch(server, source=str(clip), prompt="?")).is_error


async def test_nothing_is_left_behind_after_an_upload(
        server, clip, fake_litellm, tiny_inline, workdir):
    fake_litellm.queue = [UPLOADED, FAILED, {"deleted": True}]
    await watch(server, source=str(clip), prompt="?")
    assert not workdir.exists() or list(workdir.iterdir()) == []


@pytest.fixture
def probe_bytes(ffmpeg, tmp_path):
    async def inspect(data: bytes):
        path = tmp_path / "uploaded.mp4"
        path.write_bytes(data)
        return await ffmpeg.probe(path)
    return inspect
