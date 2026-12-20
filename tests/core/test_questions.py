"""The flow every media question shares (ADR 0009), tested through a minimal subclass.

The subclass prepares a file of a chosen size without ffmpeg, so these tests run anywhere; the
audio and video tool tests check each server's own hooks against real recordings.
"""

import contextlib
from types import SimpleNamespace

import pytest

from conftest import completion_response
from mymcps.core import questions
from mymcps.core.abilities import AUDIO_INPUT
from mymcps.core.errors import (
    ContextTooLongError,
    InputError,
    ProviderError,
    UnsupportedCapabilityError,
)
from mymcps.core.questions import MediaLimits, MediaQuestion, MediaTooLong, PreparedMedia
from mymcps.core.spec import Purpose, ServerSpec

SPEC = ServerSpec("probe", purposes=(Purpose("ask", "answering questions about sounds"),))
MODEL = "gemini/gemini-2.5-flash"


class Opened:
    """What ``open`` gives: a checked file that is kept until it is closed."""

    def __init__(self, start, end):
        self.start, self.end = start, end

    def close(self):
        pass

    async def sha256(self):
        return "0" * 64


class Probe(MediaQuestion):
    purpose, ability, noun = "ask", AUDIO_INPUT, "recording"
    advice = "Try a shorter range with `start` and `end`."

    def __init__(self, ctx, tmp_path, *, size=10, offset=0.0, seconds=5.0, limits=None):
        super().__init__(ctx)
        self.file = tmp_path / "prepared.bin"
        self.file.write_bytes(b"x" * size)
        self.offset = offset
        self.seconds = seconds
        self.limits = limits or MediaLimits()
        self.prepared_with = None

    def cannot_read(self, resolved):
        return f"{resolved.model} cannot hear."

    def limits_for(self, vendor):
        return self.limits

    async def open(self, source, start, end, limits):
        self.prepared_with = (source, start, end, limits)
        if limits.max_seconds is not None and self.seconds > limits.max_seconds:
            raise MediaTooLong(self.seconds, limits.max_seconds)
        return Opened(start or 0.0, end or self.seconds)

    @contextlib.asynccontextmanager
    async def prepared(self, opened, limits):
        yield PreparedMedia(self.file, "audio/mpeg", self.file.stat().st_size, self.offset,
                            self.seconds)

    def inline_part(self, media):
        return {"type": "inline", "size": media.size}


@pytest.fixture
def ctx(make_ctx):
    return make_ctx(server=SPEC, sections={"probe": {"ask_model": MODEL}})


HOOKS = ("cannot_read", "limits_for", "open", "prepared", "inline_part")


@pytest.mark.parametrize("missing", HOOKS)
def test_a_question_that_forgets_a_hook_cannot_be_built(ctx, missing):
    """Every hook is required, the check (`open`) and the preparing (`prepared`) included, so a
    class that forgets one fails when it is built, not when the first question is asked."""
    members = {name: Probe.__dict__[name] for name in HOOKS if name != missing}
    incomplete = type("Incomplete", (MediaQuestion,), {
        **members, "purpose": "ask", "ability": AUDIO_INPUT, "noun": "recording",
        "advice": "Try a shorter range."})
    with pytest.raises(TypeError, match=missing):
        incomplete(ctx)


def content_sent(fake_litellm, index=0):
    return [kw for name, kw in fake_litellm.calls if name == "acompletion"][index][
        "messages"][0]["content"]


async def test_a_small_file_goes_inline_beside_the_prompt(ctx, fake_litellm, tmp_path):
    fake_litellm.response = completion_response("A dog barks.")
    answer = await Probe(ctx, tmp_path).ask("in.wav", "What is it?")
    assert answer == "A dog barks."
    assert content_sent(fake_litellm) == [{"type": "text", "text": "What is it?"},
                                          {"type": "inline", "size": 10}]


async def test_a_model_known_not_to_read_the_medium_is_refused_before_anything_is_prepared(
        ctx, fake_litellm, tmp_path):
    probe = Probe(ctx, tmp_path)
    with pytest.raises(UnsupportedCapabilityError, match="openai/gpt-3.5-turbo cannot hear"):
        await probe.ask("in.wav", "?", model="openai/gpt-3.5-turbo")
    assert probe.prepared_with is None and fake_litellm.calls == []


async def test_an_empty_answer_is_an_error(ctx, fake_litellm, tmp_path):
    fake_litellm.response = completion_response("")
    with pytest.raises(ProviderError, match="empty answer"):
        await Probe(ctx, tmp_path).ask("in.wav", "?")


async def test_cited_moments_are_asked_for_and_moved_onto_the_original(
        ctx, fake_litellm, tmp_path):
    fake_litellm.response = completion_response("A bark at [00:00:05].")
    answer = await Probe(ctx, tmp_path, offset=60.0).ask("in.wav", "When?", timestamps=True)
    assert answer == "A bark at [00:01:05]."
    question = content_sent(fake_litellm)[0]["text"]
    assert question.startswith("When?") and "[hh:mm:ss]" in question and "recording" in question


async def test_without_timestamps_the_answer_is_left_as_it_is(ctx, fake_litellm, tmp_path):
    fake_litellm.response = completion_response("A bark at [00:00:05].")
    answer = await Probe(ctx, tmp_path, offset=60.0).ask("in.wav", "When?")
    assert answer == "A bark at [00:00:05]."
    assert content_sent(fake_litellm)[0]["text"] == "When?"


# ── over the inline limit: the Files API ─────────────────────────────────────────────────

UPLOADED = SimpleNamespace(id="files/abc123")
PROCESSING = SimpleNamespace(id="files/abc123", status="uploaded", status_details=None)
ACTIVE = SimpleNamespace(id="files/abc123", status="processed", status_details=None)
FAILED = SimpleNamespace(id="files/abc123", status="error", status_details="bad codec")
UPLOADS = MediaLimits(inline_bytes=50, files_api=True)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    waits = []

    async def pause(seconds):
        waits.append(seconds)

    monkeypatch.setattr(questions, "_pause", pause)
    return waits


def names(fake_litellm):
    return [name for name, _ in fake_litellm.calls]


async def test_a_file_over_the_inline_limit_is_uploaded_and_asked_about_once_active_then_deleted(
        ctx, fake_litellm, tmp_path, no_waiting):
    fake_litellm.queue = [UPLOADED, PROCESSING, PROCESSING, ACTIVE,
                          completion_response("ok"), {"deleted": True}]
    answer = await Probe(ctx, tmp_path, size=100, limits=UPLOADS).ask("in.wav", "?")
    assert answer == "ok"
    assert names(fake_litellm) == ["acreate_file", "afile_retrieve", "afile_retrieve",
                                   "afile_retrieve", "acompletion", "afile_delete"]
    assert no_waiting == [2.0, 2.0]
    assert fake_litellm.uploads == [b"x" * 100]
    assert content_sent(fake_litellm)[1] == {
        "type": "file", "file": {"file_id": "files/abc123", "format": "audio/mpeg"}}
    assert fake_litellm.calls[-1][1]["file_id"] == "files/abc123"


async def test_the_upload_is_deleted_when_the_question_fails(ctx, fake_litellm, tmp_path):
    fake_litellm.queue = [UPLOADED, ACTIVE, RuntimeError("boom"), {"deleted": True}]
    with pytest.raises(ProviderError, match="boom"):
        await Probe(ctx, tmp_path, size=100, limits=UPLOADS).ask("in.wav", "?")
    assert names(fake_litellm)[-1] == "afile_delete"


async def test_a_failed_delete_does_not_lose_the_answer(ctx, fake_litellm, tmp_path):
    fake_litellm.queue = [UPLOADED, ACTIVE, completion_response("ok"), RuntimeError("gone")]
    assert await Probe(ctx, tmp_path, size=100, limits=UPLOADS).ask("in.wav", "?") == "ok"


async def test_a_file_the_vendor_could_not_process_is_an_error_and_is_deleted(
        ctx, fake_litellm, tmp_path):
    fake_litellm.queue = [UPLOADED, PROCESSING, FAILED, {"deleted": True}]
    with pytest.raises(ProviderError, match="could not process the recording: bad codec"):
        await Probe(ctx, tmp_path, size=100, limits=UPLOADS).ask("in.wav", "?")
    assert names(fake_litellm)[-1] == "afile_delete" and "acompletion" not in names(fake_litellm)


async def test_a_file_that_never_becomes_active_gives_up_and_is_deleted(
        ctx, fake_litellm, tmp_path, monkeypatch):
    monkeypatch.setattr(questions, "ACTIVE_TIMEOUT", 4.0)
    fake_litellm.queue = [UPLOADED, PROCESSING, PROCESSING, PROCESSING, {"deleted": True}]
    with pytest.raises(ProviderError, match="recording was not ready"):
        await Probe(ctx, tmp_path, size=100, limits=UPLOADS).ask("in.wav", "?")
    assert names(fake_litellm)[-1] == "afile_delete" and "acompletion" not in names(fake_litellm)


async def test_a_file_over_the_largest_the_files_api_takes_is_refused_before_any_call(
        ctx, fake_litellm, tmp_path):
    limits = MediaLimits(inline_bytes=50, files_api=True, max_bytes=80)
    with pytest.raises(InputError) as caught:
        await Probe(ctx, tmp_path, size=100, limits=limits).ask("in.wav", "?")
    assert "`start` and `end`" in str(caught.value) and fake_litellm.calls == []


# ── over the inline limit with no Files API: sent anyway ─────────────────────────────────

NO_UPLOADS = MediaLimits(inline_bytes=50)


async def test_with_no_files_api_an_oversized_file_is_still_sent_inline(
        ctx, fake_litellm, tmp_path):
    fake_litellm.response = completion_response("the vendor took it")
    answer = await Probe(ctx, tmp_path, size=100, limits=NO_UPLOADS).ask("in.wav", "?")
    assert answer == "the vendor took it" and names(fake_litellm) == ["acompletion"]
    assert content_sent(fake_litellm)[1] == {"type": "inline", "size": 100}


async def test_a_vendor_error_on_an_oversized_file_keeps_its_words_and_gets_the_way_forward(
        ctx, fake_litellm, tmp_path):
    fake_litellm.raises = RuntimeError("400 Bad Request")
    with pytest.raises(ProviderError) as caught:
        await Probe(ctx, tmp_path, size=2_500_000,
                    limits=MediaLimits(inline_bytes=1_000_000)).ask("in.wav", "?")
    message = str(caught.value)
    assert "400 Bad Request" in message
    assert "2.5 MB" in message and "1 MB" in message and "gemini" in message
    assert "if the error is about size" in message.lower()
    assert "`start` and `end`" in message


async def test_a_vendor_error_on_a_file_within_the_limit_is_left_as_it_is(
        ctx, fake_litellm, tmp_path):
    fake_litellm.raises = RuntimeError("400 Bad Request")
    with pytest.raises(ProviderError) as caught:
        await Probe(ctx, tmp_path, size=10, limits=NO_UPLOADS).ask("in.wav", "?")
    assert "start" not in str(caught.value)


# ── too long for one request ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("seconds, cap, said", [
    (2 * 3600, 1.5 * 3600, "2.0 hours long, over the 1.5 hours"),
    (300, 120, "5.0 minutes long, over the 2.0 minutes"),
    (5, 3, "5 seconds long, over the 3 seconds"),
])
async def test_a_range_over_the_vendors_cap_names_the_vendor_and_the_way_forward(
        ctx, fake_litellm, tmp_path, seconds, cap, said):
    probe = Probe(ctx, tmp_path, seconds=seconds, limits=MediaLimits(max_seconds=cap))
    with pytest.raises(InputError) as caught:
        await probe.ask("in.wav", "?")
    message = str(caught.value)
    assert f"The recording is {said} gemini takes in one request." in message
    assert message.endswith(Probe.advice) and fake_litellm.calls == []


class ContextWindowExceededError(Exception):
    pass


async def test_a_file_the_provider_finds_too_long_keeps_its_words_and_gets_the_way_forward(
        ctx, fake_litellm, tmp_path):
    fake_litellm.raises = ContextWindowExceededError("input token count: 1132247")
    with pytest.raises(ContextTooLongError) as caught:
        await Probe(ctx, tmp_path).ask("in.wav", "?")
    message = str(caught.value)
    assert "input token count: 1132247" in message and message.endswith(Probe.advice)
