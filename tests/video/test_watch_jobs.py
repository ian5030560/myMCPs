"""watch_video answers at once with a job id; check_video_status reports on it (ADR 0010)."""

import asyncio
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import Client

from conftest import VIDEO_MODELS, completion_response
from mymcps.video import limits
from mymcps.video.server import VideoServer

pytestmark = pytest.mark.ffmpeg


async def call(server, tool, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool(tool, args)


def text_of(result):
    return result.content[0].text


def job_id(result):
    return re.search(r'job_id="([0-9a-f]+)"', text_of(result)).group(1)


def no_job(server):
    folder = server.ctx.outputs.base_directory() / ".jobs"
    return not folder.exists() or not list(folder.glob("*.json"))


async def test_the_call_answers_with_a_job_and_the_model_runs_in_the_background(
        server, fake_litellm, clip):
    fake_litellm.gate = asyncio.Event()
    fake_litellm.response = completion_response("A test pattern.")
    result = await call(server, "watch_video", source=str(clip), prompt="What is it?")
    assert not result.is_error
    assert "check_video_status" in text_of(result) and "30 seconds" in text_of(result)
    status = await call(server, "check_video_status", job_id=job_id(result))
    assert "running" in text_of(status)
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert [name for name, _ in fake_litellm.calls] == ["acompletion"]


async def test_a_completed_job_returns_the_answer_and_its_file(server, fake_litellm, clip):
    fake_litellm.response = completion_response("A test pattern.")
    started = await call(server, "watch_video", source=str(clip), prompt="What is it?")
    await server.ctx.jobs.settle()
    status = text_of(await call(server, "check_video_status", job_id=job_id(started)))
    assert "completed" in status and status.endswith("A test pattern.")
    saved = Path(re.search(r"Saved to (.+\.txt)", status).group(1))
    assert saved.name.startswith("answer-")
    assert saved.parent == server.ctx.outputs.base_directory()
    assert saved.read_text(encoding="utf-8") == "A test pattern."


async def test_a_failing_model_call_is_a_failed_job_with_the_reason(
        server, fake_litellm, clip, workdir):
    fake_litellm.raises = RuntimeError("the vendor is down")
    started = await call(server, "watch_video", source=str(clip), prompt="?", start=1)
    assert not started.is_error
    await server.ctx.jobs.settle()
    status = text_of(await call(server, "check_video_status", job_id=job_id(started)))
    assert "failed" in status and "the vendor is down" in status
    assert not list(workdir.glob("*"))


async def test_an_unknown_job_is_reported(server):
    status = text_of(await call(server, "check_video_status", job_id="nope"))
    assert "unknown" in status.lower() or "no job" in status.lower()


# ── the same request is the same job ─────────────────────────────────────────────────────

async def test_the_same_question_twice_is_one_job_and_one_model_call(
        server, fake_litellm, clip, workdir):
    fake_litellm.gate = asyncio.Event()
    fake_litellm.response = completion_response("ok")
    first = await call(server, "watch_video", source=str(clip), prompt="?", start="0:01", end=4)
    second = await call(server, "watch_video", source=str(clip), prompt="?", start=1,
                        end="00:04")
    assert job_id(first) == job_id(second)
    assert "nothing new was sent" in text_of(second)
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert len(fake_litellm.calls) == 1
    assert not list(workdir.glob("*"))


@pytest.mark.parametrize("change", [{"prompt": "Who is there?"}, {"timestamps": True},
                                    {"start": 1}, {"model": "gemini/gemini-2.5-pro"}])
async def test_a_different_request_is_a_new_job(server, fake_litellm, clip, change):
    fake_litellm.response = completion_response("ok")
    first = await call(server, "watch_video", source=str(clip), prompt="What is it?")
    second = await call(server, "watch_video", **{
        "source": str(clip), "prompt": "What is it?", **change})
    assert job_id(first) != job_id(second)


async def test_a_repeat_by_url_deletes_its_own_download(
        serve_url, clip, fake_litellm, workdir, tmp_path):
    fake_litellm.gate = asyncio.Event()
    fake_litellm.response = completion_response("ok")
    server = serve_url(clip.read_bytes(), "video/mp4", sections={"video": VIDEO_MODELS})
    before = set(Path(tempfile.gettempdir()).glob("mymcps-dl-*"))
    first = await call(server, "watch_video", source="https://example.com/a.mp4", prompt="?")
    assert len(set(Path(tempfile.gettempdir()).glob("mymcps-dl-*")) - before) == 1
    second = await call(server, "watch_video", source="https://example.com/b.mp4", prompt="?")
    assert job_id(first) == job_id(second)
    # the repeat downloaded its own copy and deleted it; only the running job's copy remains
    assert len(set(Path(tempfile.gettempdir()).glob("mymcps-dl-*")) - before) == 1
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert len(fake_litellm.calls) == 1
    assert set(Path(tempfile.gettempdir()).glob("mymcps-dl-*")) == before
    assert not list(workdir.glob("*"))


# ── errors come back from the call, with no job ──────────────────────────────────────────

async def test_a_video_over_the_cap_fails_in_the_call_with_two_ways_forward(
        server, fake_litellm, clip, monkeypatch, workdir):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(max_seconds=3.0))
    result = await call(server, "watch_video", source=str(clip), prompt="?")
    assert result.is_error
    assert "`start` and `end`" in text_of(result) and "`extract_frames`" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)
    assert not list(workdir.glob("*"))


@pytest.mark.parametrize("args", [{"start": 4, "end": 2}, {"model": "openai/gpt-3.5-turbo"}])
async def test_errors_in_the_call_create_no_job(server, fake_litellm, clip, args):
    result = await call(server, "watch_video", source=str(clip), prompt="?", **args)
    assert result.is_error
    assert fake_litellm.calls == [] and no_job(server)


async def test_a_file_that_is_not_a_video_creates_no_job(server, fake_litellm, tone):
    result = await call(server, "watch_video", source=str(tone), prompt="?")
    assert result.is_error
    assert fake_litellm.calls == [] and no_job(server)


async def test_a_web_page_creates_no_job(serve_url, fake_litellm):
    server = serve_url(b"<html></html>", "text/html", sections={"video": VIDEO_MODELS})
    result = await call(server, "watch_video", source="https://example.com/v", prompt="?")
    assert result.is_error and "download the video first" in text_of(result).lower()
    assert fake_litellm.calls == [] and no_job(server)


async def test_no_model_configured_creates_no_job(bare_server, fake_litellm, clip):
    result = await call(bare_server, "watch_video", source=str(clip), prompt="?")
    assert result.is_error and "watch_model" in text_of(result)
    assert no_job(bare_server)


async def test_an_output_folder_that_cannot_be_written(make_ctx, ffmpeg, fake_litellm, clip,
                                                       tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")
    sections = {"video": {**VIDEO_MODELS, "output_dir": str(blocked / "out")}}
    server = VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg, sections=sections))
    result = await call(server, "watch_video", source=str(clip), prompt="?")
    assert result.is_error and "output folder" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)


async def test_a_job_running_when_the_server_stopped_is_interrupted(
        server, make_ctx, ffmpeg, fake_litellm, clip):
    fake_litellm.gate = asyncio.Event()
    fake_litellm.response = completion_response("ok")
    started = await call(server, "watch_video", source=str(clip), prompt="?")
    restarted = VideoServer(make_ctx(server=VideoServer.spec, ffmpeg=ffmpeg))
    status = text_of(await call(restarted, "check_video_status", job_id=job_id(started)))
    assert "interrupted" in status
    assert str(server.ctx.outputs.base_directory()) in status
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()


# ── an upload is deleted when the job ends ───────────────────────────────────────────────

UPLOADED = SimpleNamespace(id="files/abc123")
ACTIVE = SimpleNamespace(id="files/abc123", status="processed", status_details=None)


async def test_the_uploaded_video_is_deleted_when_the_job_ends(
        server, fake_litellm, clip, monkeypatch, workdir):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(
        inline_bytes=1000, files_api=True))
    fake_litellm.queue = [UPLOADED, ACTIVE, completion_response("A pattern."), {"deleted": True}]
    started = await call(server, "watch_video", source=str(clip), prompt="?")
    await server.ctx.jobs.settle()
    assert [name for name, _ in fake_litellm.calls] == [
        "acreate_file", "afile_retrieve", "acompletion", "afile_delete"]
    status = text_of(await call(server, "check_video_status", job_id=job_id(started)))
    assert status.endswith("A pattern.")
    assert not list(workdir.glob("*"))


async def test_the_uploaded_video_is_deleted_when_the_job_fails(
        server, fake_litellm, clip, monkeypatch, workdir):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.MediaLimits(
        inline_bytes=1000, files_api=True))
    fake_litellm.queue = [UPLOADED, ACTIVE, RuntimeError("boom"), {"deleted": True}]
    started = await call(server, "watch_video", source=str(clip), prompt="?")
    await server.ctx.jobs.settle()
    assert [name for name, _ in fake_litellm.calls][-1] == "afile_delete"
    status = text_of(await call(server, "check_video_status", job_id=job_id(started)))
    assert "failed" in status
    assert not list(workdir.glob("*"))


# ── configuration and descriptions ───────────────────────────────────────────────────────

def test_the_video_server_accepts_the_window_in_its_config_file(tmp_path):
    from mymcps.core.config import SettingsLoader
    from mymcps.core.errors import ConfigError

    path = tmp_path / "config.toml"
    path.write_text("[video]\nwatch_model = 'gemini/x'\nduplicate_window_minutes = 30\n")
    load = SettingsLoader(VideoServer.spec, path, known_servers={"video"}, environ={}).load
    assert load().section("video").option("duplicate_window_minutes") == 30
    for bad in (0, -5):
        path.write_text(f"[video]\nwatch_model = 'gemini/x'\nduplicate_window_minutes = {bad}\n")
        with pytest.raises(ConfigError):
            load()


async def test_the_tool_descriptions_tell_the_agent_about_jobs(server):
    async with Client(server.mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    description = tools["watch_video"].description
    assert "job id" in description and "check_video_status" in description
    assert "30 seconds" in description
    assert "watch_video" in tools["check_video_status"].description
    assert "check_video_status" in server.instructions
    assert "job" not in tools["extract_frames"].description.lower()
    assert "job" not in tools["video_info"].description.lower()
