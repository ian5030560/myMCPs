"""Image generation runs as a job: the tool answers at once with a job id, and
check_generation_status reports on it (issue #6). Tested through the in-memory MCP client, with a
fake model that is held back by an event instead of sleeping."""

import asyncio
import re

import pytest
from mcp import Client
from mcp.types import ImageContent, TextContent

from conftest import image_response, png_bytes
from mymcps.image.server import ImageServer


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


def images_of(result) -> list:
    return [c for c in result.content if isinstance(c, ImageContent)]


def job_id_of(result) -> str:
    found = re.search(r"\bjob ([0-9a-f]{12})\b", text_of(result))
    assert found, f"no job id in: {text_of(result)}"
    return found.group(1)


@pytest.fixture
def slow_model(fake_litellm):
    """A model that does not answer until the test lets it."""
    fake_litellm.gate = asyncio.Event()
    fake_litellm.response = image_response(png_bytes())
    yield fake_litellm.gate
    fake_litellm.gate.set()          # never leave a background job waiting


async def test_generate_image_answers_at_once_with_a_job_id(make_ctx, slow_model):
    async with Client(ImageServer(make_ctx()).mcp) as client:
        result = await asyncio.wait_for(          # a hang here is the failure this guards
            client.call_tool("generate_image", {"prompt": "a cat"}), timeout=5)
    assert not result.is_error
    assert images_of(result) == []
    text = text_of(result)
    assert job_id_of(result) in text
    assert "check_generation_status" in text
    assert "generate_image again" in text      # the agent is told not to send it twice


async def test_check_reports_running_then_the_finished_images(make_ctx, slow_model):
    ctx = make_ctx()
    async with Client(ImageServer(ctx).mcp) as client:
        started = await client.call_tool("generate_image", {"prompt": "a cat"})
        job_id = job_id_of(started)

        running = await client.call_tool("check_generation_status", {"job_id": job_id})
        assert not running.is_error and images_of(running) == []
        assert "running" in text_of(running)

        slow_model.set()
        done = await finished(client, job_id)
    assert not done.is_error
    assert "completed" in text_of(done)
    assert len(images_of(done)) == 1
    saved = [line for line in text_of(done).splitlines() if line.endswith(".png")]
    assert len(saved) == 1 and saved[0].startswith(str(ctx.outputs.directory()))


async def finished(client, job_id: str, tries: int = 200):
    """Poll until the job has left `running` (the fake model answers within a few loop turns)."""
    for _ in range(tries):
        result = await client.call_tool("check_generation_status", {"job_id": job_id})
        if "running" not in text_of(result).split("\n", 1)[0]:
            return result
        await asyncio.sleep(0.01)
    raise AssertionError("the job never finished")


async def test_a_failed_job_keeps_saying_why(make_ctx, fake_litellm):
    fake_litellm.raises = RuntimeError("the model exploded")
    async with Client(ImageServer(make_ctx()).mcp) as client:
        started = await client.call_tool("generate_image", {"prompt": "a cat"})
        first = await finished(client, job_id_of(started))
        second = await client.call_tool("check_generation_status", {"job_id": job_id_of(started)})
    assert not first.is_error and "failed" in text_of(first)
    assert "the model exploded" in text_of(first)
    assert images_of(first) == []
    assert text_of(second) == text_of(first)


async def test_an_unknown_job_id_is_explained(make_ctx):
    async with Client(ImageServer(make_ctx()).mcp) as client:
        result = await client.call_tool("check_generation_status", {"job_id": "0123456789ab"})
    assert not result.is_error
    assert "unknown" in text_of(result).lower() and "0123456789ab" in text_of(result)


# ── the same request is not paid for twice ───────────────────────────────


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def model_calls(fake_litellm) -> int:
    return len(fake_litellm.calls)


async def test_the_same_request_while_running_returns_the_same_job(make_ctx, slow_model,
                                                                   fake_litellm):
    async with Client(ImageServer(make_ctx()).mcp) as client:
        first = await client.call_tool("generate_image", {"prompt": "a cat"})
        again = await client.call_tool("generate_image", {"prompt": "a cat"})
        slow_model.set()
        await finished(client, job_id_of(first))
    assert job_id_of(again) == job_id_of(first)
    assert "already" in text_of(again)
    assert model_calls(fake_litellm) == 1


async def test_a_finished_request_is_not_repeated_inside_the_window(make_ctx, fake_litellm):
    fake_litellm.response = image_response(png_bytes())
    async with Client(ImageServer(make_ctx()).mcp) as client:
        first = await client.call_tool("generate_image", {"prompt": "a cat"})
        await finished(client, job_id_of(first))
        again = await client.call_tool("generate_image", {"prompt": "a cat"})
    assert job_id_of(again) == job_id_of(first)
    assert model_calls(fake_litellm) == 1


async def test_a_different_request_starts_a_new_job(make_ctx, slow_model, fake_litellm):
    async with Client(ImageServer(make_ctx()).mcp) as client:
        cat = await client.call_tool("generate_image", {"prompt": "a cat"})
        dog = await client.call_tool("generate_image", {"prompt": "a dog"})
        bigger = await client.call_tool("generate_image", {"prompt": "a cat", "size": "1536x1024"})
        slow_model.set()
    assert len({job_id_of(cat), job_id_of(dog), job_id_of(bigger)}) == 3


async def test_the_same_request_after_the_window_starts_a_new_job(make_ctx, fake_litellm):
    fake_litellm.response = image_response(png_bytes())
    ctx, clock = make_ctx(), Clock()
    ctx.jobs.clock = clock
    async with Client(ImageServer(ctx).mcp) as client:
        first = await client.call_tool("generate_image", {"prompt": "a cat"})
        await ctx.jobs.settle()
        clock.now += 11 * 60
        again = await client.call_tool("generate_image", {"prompt": "a cat"})
        await ctx.jobs.settle()
    assert job_id_of(again) != job_id_of(first)
    assert model_calls(fake_litellm) == 2


async def test_a_failed_request_can_be_sent_again(make_ctx, fake_litellm):
    fake_litellm.raises = RuntimeError("blocked")
    ctx = make_ctx()
    async with Client(ImageServer(ctx).mcp) as client:
        first = await client.call_tool("generate_image", {"prompt": "a cat"})
        await ctx.jobs.settle()
        again = await client.call_tool("generate_image", {"prompt": "a cat"})
        await ctx.jobs.settle()
    assert job_id_of(again) != job_id_of(first)


async def test_the_same_edit_is_not_repeated_but_another_image_is_new(
        make_ctx, slow_model, fake_litellm, photo, tmp_path):
    other = tmp_path / "other.png"
    other.write_bytes(png_bytes((64, 48), "green"))
    async with Client(ImageServer(make_ctx()).mcp) as client:
        args = {"image": str(photo), "prompt": "make it night"}
        first = await client.call_tool("edit_image", args)
        again = await client.call_tool("edit_image", args)
        different = await client.call_tool("edit_image", {**args, "image": str(other)})
        slow_model.set()
    assert job_id_of(again) == job_id_of(first)
    assert job_id_of(different) != job_id_of(first)


# ── a restart of the server ──────────────────────────────────────────────


async def test_a_finished_job_can_still_be_fetched_after_a_restart(make_ctx, fake_litellm):
    fake_litellm.response = image_response(png_bytes())
    before = make_ctx()
    async with Client(ImageServer(before).mcp) as client:
        job_id = job_id_of(await client.call_tool("generate_image", {"prompt": "a cat"}))
        await before.jobs.settle()
    async with Client(ImageServer(make_ctx()).mcp) as client:       # a new process, same folder
        result = await client.call_tool("check_generation_status", {"job_id": job_id})
        again = await client.call_tool("generate_image", {"prompt": "a cat"})
    assert "completed" in text_of(result) and len(images_of(result)) == 1
    assert job_id_of(again) == job_id and model_calls(fake_litellm) == 1


async def test_a_job_cut_off_by_a_restart_is_reported_as_interrupted(make_ctx, slow_model):
    before = make_ctx()
    async with Client(ImageServer(before).mcp) as client:
        job_id = job_id_of(await client.call_tool("generate_image", {"prompt": "a cat"}))
    after = make_ctx()
    async with Client(ImageServer(after).mcp) as client:
        result = await client.call_tool("check_generation_status", {"job_id": job_id})
        resent = await client.call_tool("generate_image", {"prompt": "a cat"})
    text = text_of(result)
    assert not result.is_error and "interrupted" in text
    assert str(after.outputs.base_directory()) in text      # where the image may have landed
    assert job_id_of(resent) != job_id                      # an interrupted job can be redone


async def test_finished_jobs_are_forgotten_after_a_day_but_running_ones_never(
        make_ctx, fake_litellm):
    fake_litellm.response = image_response(png_bytes())
    ctx, clock = make_ctx(), Clock()
    ctx.jobs.clock = clock
    async with Client(ImageServer(ctx).mcp) as client:
        job_id = job_id_of(await client.call_tool("generate_image", {"prompt": "a cat"}))
        await ctx.jobs.settle()
        clock.now += 23 * 3600
        assert "completed" in text_of(
            await client.call_tool("check_generation_status", {"job_id": job_id}))
        clock.now += 2 * 3600
        gone = await client.call_tool("check_generation_status", {"job_id": job_id})
    assert "unknown" in text_of(gone).lower()
    assert "24 hours" in text_of(gone)


async def test_a_running_job_does_not_expire(make_ctx, slow_model):
    ctx, clock = make_ctx(), Clock()
    ctx.jobs.clock = clock
    async with Client(ImageServer(ctx).mcp) as client:
        job_id = job_id_of(await client.call_tool("generate_image", {"prompt": "a cat"}))
        clock.now += 3 * 24 * 3600
        result = await client.call_tool("check_generation_status", {"job_id": job_id})
    assert "running" in text_of(result)


# ── the rest of the contract ─────────────────────────────────────────────


async def test_the_job_goes_on_when_the_client_session_ends(make_ctx, slow_model):
    """A client that gives up (or is closed) does not stop the job: another session finds it."""
    server = ImageServer(make_ctx())
    async with Client(server.mcp) as client:
        job_id = job_id_of(await client.call_tool("generate_image", {"prompt": "a cat"}))
    slow_model.set()
    async with Client(server.mcp) as client:
        result = await finished(client, job_id)
    assert "completed" in text_of(result) and len(images_of(result)) == 1


async def test_the_duplicate_window_can_be_set_in_the_config(make_ctx, fake_litellm):
    fake_litellm.response = image_response(png_bytes())
    sections = {"image": {"gen_model": "openai/gpt-image-2", "duplicate_window_minutes": 30}}
    ctx, clock = make_ctx(sections=sections), Clock()
    ctx.jobs.clock = clock
    async with Client(ImageServer(ctx).mcp) as client:
        first = await client.call_tool("generate_image", {"prompt": "a cat"})
        await ctx.jobs.settle()
        clock.now += 20 * 60
        again = await client.call_tool("generate_image", {"prompt": "a cat"})
        clock.now += 20 * 60                    # 40 minutes after the first image was finished
        later = await client.call_tool("generate_image", {"prompt": "a cat"})
        await ctx.jobs.settle()
    assert job_id_of(again) == job_id_of(first)
    assert job_id_of(later) != job_id_of(first)


async def test_the_tool_descriptions_tell_the_agent_about_jobs(make_ctx):
    async with Client(ImageServer(make_ctx()).mcp) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    for name in ("generate_image", "edit_image"):
        assert "job id" in tools[name].description
        assert "check_generation_status" in tools[name].description
    assert "job_id" in tools["check_generation_status"].input_schema["properties"]


def test_the_image_server_accepts_the_window_in_its_config_file(tmp_path):
    from mymcps.core.config import SettingsLoader
    from mymcps.core.errors import ConfigError

    path = tmp_path / "config.toml"
    path.write_text("[image]\ngen_model = 'openai/x'\nduplicate_window_minutes = 30\n")
    load = SettingsLoader(ImageServer.spec, path, known_servers={"image"}, environ={}).load
    assert load().section("image").option("duplicate_window_minutes") == 30
    path.write_text("[image]\ngen_model = 'openai/x'\nduplicate_window_minutes = 0\n")
    with pytest.raises(ConfigError):
        load()


async def test_a_server_sharing_the_folder_sees_a_job_another_one_finishes(
        make_ctx, slow_model):
    """Two clients can each run a server over the same output folder."""
    owner, other = make_ctx(), make_ctx()
    async with Client(ImageServer(owner).mcp) as first, Client(ImageServer(other).mcp) as second:
        job_id = job_id_of(await first.call_tool("generate_image", {"prompt": "a cat"}))
        early = await second.call_tool("check_generation_status", {"job_id": job_id})
        assert "interrupted" in text_of(early)     # nothing in that server runs it
        slow_model.set()
        await owner.jobs.settle()
        later = await second.call_tool("check_generation_status", {"job_id": job_id})
    assert "completed" in text_of(later) and len(images_of(later)) == 1


async def test_settle_returns_when_the_job_has_already_finished(make_ctx):
    # On Python 3.12 awaiting gather() of finished tasks does not yield to the event loop, so a
    # settle() that waited for the tasks' done-callbacks spun forever instead of returning.
    from mymcps.core.jobs import Plan

    async def quick() -> list:
        return []

    ctx = make_ctx()
    ctx.jobs.start("generate_image", Plan("same", quick))
    await asyncio.sleep(0)                        # the job runs to its end here
    await asyncio.wait_for(ctx.jobs.settle(), timeout=5)


async def test_edit_image_start_message_names_edit_image(make_ctx, slow_model, tmp_path):
    source = tmp_path / "in.png"
    source.write_bytes(png_bytes())
    async with Client(ImageServer(make_ctx()).mcp) as client:
        result = await client.call_tool("edit_image", {"image": str(source), "prompt": "blue"})
    text = text_of(result)
    assert "edit_image again" in text
    assert "generate_image" not in text and "generated" not in text
    assert "20 seconds" in text
