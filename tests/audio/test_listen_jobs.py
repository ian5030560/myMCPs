"""listen_audio answers at once with a job id; check_audio_status reports on it (ADR 0010)."""

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import Client

from conftest import AUDIO_MODELS, completion_response
from mymcps.audio import limits
from mymcps.audio.server import AudioServer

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
        server, fake_litellm, tone):
    fake_litellm.gate = asyncio.Event()             # the model has not answered yet
    fake_litellm.response = completion_response("A tone.")
    result = await call(server, "listen_audio", path=str(tone), prompt="What is it?")
    assert not result.is_error
    assert "check_audio_status" in text_of(result) and "30 seconds" in text_of(result)
    status = await call(server, "check_audio_status", job_id=job_id(result))
    assert "running" in text_of(status)
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert [name for name, _ in fake_litellm.calls] == ["acompletion"]


async def test_a_completed_job_returns_the_answer_and_its_file(server, fake_litellm, tone):
    fake_litellm.response = completion_response("A steady tone.")
    started = await call(server, "listen_audio", path=str(tone), prompt="What is it?")
    await server.ctx.jobs.settle()
    status = text_of(await call(server, "check_audio_status", job_id=job_id(started)))
    assert "completed" in status and status.endswith("A steady tone.")
    saved = Path(re.search(r"Saved to (.+\.txt)", status).group(1))
    assert saved.name.startswith("answer-")
    assert saved.parent == server.ctx.outputs.base_directory()
    assert saved.read_text(encoding="utf-8") == "A steady tone."


async def test_a_failing_model_call_is_a_failed_job_with_the_reason(
        server, fake_litellm, tone, workdir):
    fake_litellm.raises = RuntimeError("the vendor is down")
    started = await call(server, "listen_audio", path=str(tone), prompt="?")
    assert not started.is_error
    await server.ctx.jobs.settle()
    status = text_of(await call(server, "check_audio_status", job_id=job_id(started)))
    assert "failed" in status and "the vendor is down" in status
    assert not list(workdir.glob("*"))


# ── the same request is the same job ─────────────────────────────────────────────────────

async def test_the_same_question_twice_is_one_job_and_one_model_call(
        server, fake_litellm, tone, workdir):
    fake_litellm.gate = asyncio.Event()
    fake_litellm.response = completion_response("ok")
    first = await call(server, "listen_audio", path=str(tone), prompt="?", start="0:01", end=4)
    second = await call(server, "listen_audio", path=str(tone), prompt="?", start=1, end="00:04")
    assert job_id(first) == job_id(second)
    assert "nothing new was sent" in text_of(second)
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert len(fake_litellm.calls) == 1
    assert not list(workdir.glob("*"))


@pytest.mark.parametrize("change", [{"prompt": "Who speaks?"}, {"timestamps": True},
                                    {"start": 1}, {"model": "gemini/gemini-2.5-pro"}])
async def test_a_different_request_is_a_new_job(server, fake_litellm, tone, change):
    fake_litellm.response = completion_response("ok")
    first = await call(server, "listen_audio", path=str(tone), prompt="What is it?")
    second = await call(server, "listen_audio", **{
        "path": str(tone), "prompt": "What is it?", **change})
    assert job_id(first) != job_id(second)


async def test_a_question_and_a_transcription_of_the_same_recording_are_two_jobs(
        server, fake_litellm, tone):
    fake_litellm.response = completion_response("ok")
    first = await call(server, "listen_audio", path=str(tone), prompt="?")
    second = await call(server, "transcribe_audio", path=str(tone))
    assert job_id(first) != job_id(second)


# ── errors come back from the call, with no job ──────────────────────────────────────────

async def test_a_recording_over_the_cap_fails_in_the_call_with_two_ways_forward(
        server, fake_litellm, tone, monkeypatch, workdir):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.VendorLimits(max_seconds=3.0))
    result = await call(server, "listen_audio", path=str(tone), prompt="?")
    assert result.is_error
    assert "`start` and `end`" in text_of(result) and "`transcribe_audio`" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)
    assert not list(workdir.glob("*"))


@pytest.mark.parametrize("args", [{"start": 4, "end": 2}, {"model": "openai/gpt-3.5-turbo"}])
async def test_errors_in_the_call_create_no_job(server, fake_litellm, tone, args):
    result = await call(server, "listen_audio", path=str(tone), prompt="?", **args)
    assert result.is_error
    assert fake_litellm.calls == [] and no_job(server)


async def test_a_file_without_sound_creates_no_job(server, fake_litellm, silent_video):
    result = await call(server, "listen_audio", path=str(silent_video), prompt="?")
    assert result.is_error and "no audio" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)


async def test_an_output_folder_that_cannot_be_written(make_ctx, ffmpeg, fake_litellm, tone,
                                                       tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")
    sections = {"audio": {**AUDIO_MODELS, "output_dir": str(blocked / "out")}}
    server = AudioServer(make_ctx(server=AudioServer.spec, ffmpeg=ffmpeg, sections=sections))
    result = await call(server, "listen_audio", path=str(tone), prompt="?")
    assert result.is_error and "output folder" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)


async def test_a_job_running_when_the_server_stopped_is_interrupted(
        server, make_ctx, ffmpeg, fake_litellm, tone):
    fake_litellm.gate = asyncio.Event()
    fake_litellm.response = completion_response("ok")
    started = await call(server, "listen_audio", path=str(tone), prompt="?")
    restarted = AudioServer(make_ctx(server=AudioServer.spec, ffmpeg=ffmpeg))
    status = text_of(await call(restarted, "check_audio_status", job_id=job_id(started)))
    assert "interrupted" in status
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()


# ── an upload is deleted when the job ends ───────────────────────────────────────────────

UPLOADED = SimpleNamespace(id="files/abc123")
ACTIVE = SimpleNamespace(id="files/abc123", status="processed", status_details=None)


async def test_the_uploaded_recording_is_deleted_when_the_job_ends(
        server, fake_litellm, tone, monkeypatch):
    monkeypatch.setitem(limits.LIMITS, "gemini", limits.VendorLimits(
        inline_bytes=1000, files_api=True))
    fake_litellm.queue = [UPLOADED, ACTIVE, completion_response("A tone."), {"deleted": True}]
    started = await call(server, "listen_audio", path=str(tone), prompt="?")
    await server.ctx.jobs.settle()
    assert [name for name, _ in fake_litellm.calls] == [
        "acreate_file", "afile_retrieve", "acompletion", "afile_delete"]
    status = text_of(await call(server, "check_audio_status", job_id=job_id(started)))
    assert status.endswith("A tone.")


# ── descriptions ─────────────────────────────────────────────────────────────────────────

async def test_the_tool_descriptions_tell_the_agent_about_jobs(server):
    async with Client(server.mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    description = tools["listen_audio"].description
    assert "job id" in description and "check_audio_status" in description
    assert "30 seconds" in description
    assert "listen_audio" in tools["check_audio_status"].description
    assert "listen_audio" in server.instructions
