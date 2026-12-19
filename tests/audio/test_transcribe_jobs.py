"""transcribe_audio answers at once with a job id; check_audio_status reports on it (ADR 0010)."""

import asyncio
import re
import tempfile
from pathlib import Path

import httpx
import pytest
import respx
from mcp import Client

from conftest import AUDIO_MODELS, transcription_response
from mymcps.audio.server import AudioServer

pytestmark = pytest.mark.ffmpeg


async def call(server, tool, **args):
    async with Client(server.mcp) as client:
        return await client.call_tool(tool, args)


def text_of(result):
    return result.content[0].text


def job_id(result):
    return re.search(r'job_id="([0-9a-f]+)"', text_of(result)).group(1)


async def test_the_call_answers_with_a_job_and_the_model_runs_in_the_background(
        server, fake_litellm, tone):
    fake_litellm.gate = asyncio.Event()             # the model has not answered yet
    fake_litellm.response = transcription_response("hello there")
    result = await call(server, "transcribe_audio", path=str(tone))
    assert not result.is_error
    assert "check_audio_status" in text_of(result) and "30 seconds" in text_of(result)
    status = await call(server, "check_audio_status", job_id=job_id(result))
    assert "running" in text_of(status)
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert [name for name, _ in fake_litellm.calls] == ["atranscription"]


async def test_a_completed_job_returns_the_transcript_and_its_file(server, fake_litellm, tone):
    fake_litellm.response = transcription_response("hello there")
    started = await call(server, "transcribe_audio", path=str(tone))
    await server.ctx.jobs.settle()
    status = text_of(await call(server, "check_audio_status", job_id=job_id(started)))
    assert "completed" in status and status.endswith("hello there")
    saved = Path(re.search(r"Saved to (.+\.txt)", status).group(1))
    assert saved.name.startswith("transcript-")
    assert saved.parent == server.ctx.outputs.base_directory()
    assert saved.read_text(encoding="utf-8") == "hello there"


async def test_a_failing_model_call_is_a_failed_job_with_the_reason(server, fake_litellm, tone):
    fake_litellm.raises = RuntimeError("the vendor is down")
    started = await call(server, "transcribe_audio", path=str(tone))
    assert not started.is_error
    await server.ctx.jobs.settle()
    status = text_of(await call(server, "check_audio_status", job_id=job_id(started)))
    assert "failed" in status and "the vendor is down" in status


async def test_an_unknown_job(server):
    status = text_of(await call(server, "check_audio_status", job_id="abc"))
    assert "Unknown job abc" in status


async def test_a_job_running_when_the_server_stopped_is_interrupted(
        server, make_ctx, ffmpeg, fake_litellm, tone):
    fake_litellm.gate = asyncio.Event()
    started = await call(server, "transcribe_audio", path=str(tone))
    restarted = AudioServer(make_ctx(server=AudioServer.spec, ffmpeg=ffmpeg))
    status = text_of(await call(restarted, "check_audio_status", job_id=job_id(started)))
    assert "interrupted" in status and str(server.ctx.outputs.base_directory()) in status
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()


# ── the same request is the same job ─────────────────────────────────────────────────────

async def test_the_same_request_twice_is_one_job_and_one_model_call(server, fake_litellm, tone):
    fake_litellm.gate = asyncio.Event()
    first = await call(server, "transcribe_audio", path=str(tone), start="0:01", end=4)
    second = await call(server, "transcribe_audio", path=str(tone), start=1, end="00:04")
    assert job_id(first) == job_id(second)
    assert "nothing new was sent" in text_of(second)
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert len(fake_litellm.calls) == 1


async def test_the_same_recording_by_another_path_is_the_same_request(
        server, fake_litellm, tone, tmp_path):
    copy = tmp_path / "copy.wav"
    copy.write_bytes(tone.read_bytes())
    first = await call(server, "transcribe_audio", path=str(tone))
    second = await call(server, "transcribe_audio", path=str(copy))
    assert job_id(first) == job_id(second)


@pytest.mark.parametrize("change", [{"language": "en"}, {"timestamps": True},
                                    {"start": 1}, {"model": "openai/brand-new-model"}])
async def test_a_different_request_is_a_new_job(server, fake_litellm, tone, change):
    fake_litellm.response = transcription_response("x", [{"start": 0.0, "text": "x"}])
    first = await call(server, "transcribe_audio", path=str(tone))
    second = await call(server, "transcribe_audio", path=str(tone), **change)
    assert job_id(first) != job_id(second)


@respx.mock
async def test_a_repeated_download_is_deleted(server, fake_litellm, tone, tmp_path, monkeypatch):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(downloads))
    respx.get("https://example.com/talk.wav").mock(
        return_value=httpx.Response(200, content=tone.read_bytes()))
    fake_litellm.gate = asyncio.Event()
    first = await call(server, "transcribe_audio", path="https://example.com/talk.wav")
    second = await call(server, "transcribe_audio", path="https://example.com/talk.wav")
    assert job_id(first) == job_id(second)
    assert len(list(downloads.glob("mymcps-dl-*"))) == 1    # only the running job's download
    fake_litellm.gate.set()
    await server.ctx.jobs.settle()
    assert len(fake_litellm.calls) == 1
    assert not list(downloads.glob("mymcps-dl-*"))


@respx.mock
async def test_no_temporary_files_remain_after_a_failed_job(
        server, fake_litellm, tone, tmp_path, monkeypatch, workdir):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(downloads))
    respx.get("https://example.com/talk.wav").mock(
        return_value=httpx.Response(200, content=tone.read_bytes()))
    fake_litellm.raises = RuntimeError("the vendor is down")
    started = await call(server, "transcribe_audio", path="https://example.com/talk.wav")
    await server.ctx.jobs.settle()
    assert "failed" in text_of(await call(server, "check_audio_status", job_id=job_id(started)))
    assert not list(downloads.glob("mymcps-dl-*")) and not list(workdir.glob("*"))


# ── errors come back from the call, with no job ──────────────────────────────────────────

def no_job(server):
    folder = server.ctx.outputs.base_directory() / ".jobs"
    return not folder.exists() or not list(folder.glob("*.json"))


@respx.mock
async def test_a_url_that_cannot_be_downloaded(server, fake_litellm):
    respx.get("https://example.com/gone.wav").mock(return_value=httpx.Response(404))
    result = await call(server, "transcribe_audio", path="https://example.com/gone.wav")
    assert result.is_error and "404" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)


async def test_an_output_folder_that_cannot_be_written(make_ctx, ffmpeg, fake_litellm, tone,
                                                       tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")
    sections = {"audio": {**AUDIO_MODELS, "output_dir": str(blocked / "out")}}
    server = AudioServer(make_ctx(server=AudioServer.spec, ffmpeg=ffmpeg, sections=sections))
    result = await call(server, "transcribe_audio", path=str(tone))
    assert result.is_error and "output folder" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)


@pytest.mark.parametrize("args", [{"start": 4, "end": 2}, {"model": "openai/gpt-3.5-turbo"}])
async def test_errors_in_the_call_create_no_job(server, fake_litellm, tone, args):
    result = await call(server, "transcribe_audio", path=str(tone), **args)
    assert result.is_error
    assert fake_litellm.calls == [] and no_job(server)


async def test_a_file_without_sound_creates_no_job(server, fake_litellm, silent_video):
    result = await call(server, "transcribe_audio", path=str(silent_video))
    assert result.is_error and "no audio" in text_of(result)
    assert fake_litellm.calls == [] and no_job(server)


# ── configuration and descriptions ───────────────────────────────────────────────────────

def test_the_audio_server_accepts_the_window_in_its_config_file(tmp_path):
    from mymcps.core.config import SettingsLoader
    from mymcps.core.errors import ConfigError

    path = tmp_path / "config.toml"
    path.write_text("[audio]\ntranscribe_model = 'openai/x'\nduplicate_window_minutes = 30\n")
    load = SettingsLoader(AudioServer.spec, path, known_servers={"audio"}, environ={}).load
    assert load().section("audio").option("duplicate_window_minutes") == 30
    path.write_text("[audio]\ntranscribe_model = 'openai/x'\nduplicate_window_minutes = 0\n")
    with pytest.raises(ConfigError):
        load()


async def test_the_tool_description_tells_the_agent_about_jobs(server):
    async with Client(server.mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    description = tools["transcribe_audio"].description
    assert "job id" in description and "check_audio_status" in description
    assert "30 seconds" in description
    assert "job_id" in tools["check_audio_status"].input_schema["properties"]
