import ast
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import mymcps
from conftest import completion_response
from mymcps.core.config import ModelSpec, ProviderSpec, Settings
from mymcps.core.errors import AuthError, ContextTooLongError, ProviderError, RateLimitError
from mymcps.core.models import ModelRegistry
from mymcps.core.responses import FileState, get_field
from mymcps.core.spec import Purpose, ServerSpec

DEMO = ServerSpec("demo", purposes=(Purpose("main", "a demo job"),))


def resolved(llm, model="openai/gpt-image-1", provider=None, **spec):
    settings = Settings(
        providers={"p": provider} if provider else {},
        models={"m": ModelSpec(model=model, provider="p" if provider else None, **spec)})
    return ModelRegistry(settings, llm, DEMO).resolve_model("m")


# A server's own calls, as it would write them.
def generate(llm, m, prompt, **kw):
    return llm.call(m, lambda lib: lib.aimage_generation(prompt=prompt, **kw))


def edit(llm, m, image, prompt):
    return llm.call(m, lambda lib: lib.aimage_edit(image=image, prompt=prompt))


def transcribe(llm, m, file):
    return llm.call(m, lambda lib: lib.atranscription(file=file))


async def test_call_kwargs_are_forwarded(llm, fake_litellm):
    m = resolved(llm, provider=ProviderSpec(api_base="http://x"), extra={"timeout": 3})
    out = await generate(llm, m, "a cat", n=2)
    name, kw = fake_litellm.calls[0]
    assert out == {"ok": "aimage_generation"} and name == "aimage_generation"
    assert kw == {"model": "openai/gpt-image-1", "prompt": "a cat", "api_base": "http://x",
                  "timeout": 3, "max_retries": 0, "n": 2}


async def test_model_calls_have_an_explicit_timeout_and_never_retry_by_themselves(
        llm, fake_litellm):
    """A hidden retry is a second bill; a job is allowed to be slow, not to be unbounded."""
    m = resolved(llm)
    fake_litellm.queue = [{}, {}, completion_response("hello"), {}]
    await generate(llm, m, "a cat")
    await edit(llm, m, b"img", "edit")
    await llm.complete(m, [{"role": "user", "content": "hi"}])
    await transcribe(llm, m, b"aud")
    assert len(fake_litellm.calls) == 4
    for _, kw in fake_litellm.calls:
        assert kw["timeout"] == 600 and kw["max_retries"] == 0


async def test_a_models_own_timeout_wins_for_questions_and_transcriptions(llm, fake_litellm):
    m = resolved(llm, extra={"timeout": 3})
    fake_litellm.queue = [completion_response("hello"), {}]
    await llm.complete(m, [{"role": "user", "content": "hi"}])
    await transcribe(llm, m, b"aud")
    for _, kw in fake_litellm.calls:
        assert kw["timeout"] == 3 and kw["max_retries"] == 0


async def test_other_calls(llm, fake_litellm):
    m = resolved(llm, "gemini/gemini-2.5-flash")
    fake_litellm.queue = [completion_response("hello"), {}, {}, {"id": "files/abc"}]
    await llm.complete(m, [{"role": "user", "content": "hi"}])
    await edit(llm, m, b"img", "edit")
    await transcribe(llm, m, b"aud")
    await llm.upload_file(m, b"file")
    await llm.delete_file(m, "files/abc")
    assert [c[0] for c in fake_litellm.calls] == [
        "acompletion", "aimage_edit", "atranscription", "acreate_file", "afile_delete"]
    assert fake_litellm.calls[3][1]["custom_llm_provider"] == "gemini"
    assert fake_litellm.calls[4][1] == {"file_id": "files/abc", "custom_llm_provider": "gemini"}


class AuthenticationError(Exception):
    pass


class RateLimitError_(Exception):
    pass


RateLimitError_.__name__ = "RateLimitError"


class BadRequestError(Exception):
    pass


class ContextWindowExceededError(BadRequestError):
    pass


async def test_a_context_window_error_is_kept_apart_with_the_providers_own_words(
        llm, fake_litellm):
    fake_litellm.raises = ContextWindowExceededError(
        "The input token count exceeds the maximum number of tokens allowed (1048576); "
        "input token count: 1073998.")
    with pytest.raises(ContextTooLongError, match="input token count: 1073998") as err:
        await llm.complete(resolved(llm, "gemini/gemini-2.5-flash"), [])
    assert "gemini/gemini-2.5-flash" in str(err.value)


async def test_any_other_bad_request_stays_a_provider_error(llm, fake_litellm):
    fake_litellm.raises = BadRequestError("invalid argument")
    with pytest.raises(ProviderError) as err:
        await llm.complete(resolved(llm, "gemini/gemini-2.5-flash"), [])
    assert not isinstance(err.value, ContextTooLongError)


async def test_auth_error_names_env_var(llm, fake_litellm):
    fake_litellm.raises = AuthenticationError("bad key")
    with pytest.raises(AuthError, match="GEMINI_API_KEY"):
        await llm.complete(resolved(llm, "gemini/x"), [])


async def test_auth_error_for_a_provider_with_its_own_key_points_at_the_provider(
        llm, fake_litellm):
    fake_litellm.raises = AuthenticationError("bad key")
    model = resolved(llm, "openai/x", provider=ProviderSpec(vendor="openai", api_key="k"))
    with pytest.raises(AuthError, match="provider `p`") as err:
        await llm.complete(model, [])
    assert "OPENAI_API_KEY" not in str(err.value)


async def test_rate_limit_and_unknown_errors(llm, fake_litellm):
    fake_litellm.raises = RateLimitError_("slow down")
    with pytest.raises(RateLimitError):
        await llm.complete(resolved(llm), [])
    fake_litellm.raises = ValueError("boom")
    with pytest.raises(ProviderError, match="boom"):
        await llm.complete(resolved(llm), [])


@pytest.mark.parametrize("message, expected", [
    ("Rate limit exceeded. Please retry in 51s or upgrade", 51.0),
    ("quota used up, retry after 2.5 seconds", 2.5),
    ("slow down, retrying in 1500ms", 1.5),
    ("quota used up, retry in 2 minutes", 120.0),
    ("Please retry in 1m30s.", 90.0),
    ("Please retry in 1 min 5 s", 65.0),
    ("retry in 1 hour", 3600.0),
    ("retry after 12", 12.0),
    ("retry in 5 more tries", 5.0),
    ("slow down", None),
])
async def test_a_rate_limit_carries_the_wait_the_provider_asked_for(
        llm, fake_litellm, message, expected):
    fake_litellm.raises = RateLimitError_(message)
    with pytest.raises(RateLimitError) as err:
        await llm.complete(resolved(llm), [])
    assert err.value.retry_after == expected


@pytest.mark.parametrize("message, permanent", [
    ("You exceeded your current quota, please check your plan and billing details", True),
    ("Error code: 429 - {'error': {'code': 'insufficient_quota'}}", True),
    ("Quota exceeded for GenerateRequestsPerDayPerProjectPerModel-FreeTier", True),
    ("Rate limit reached for tokens per min (TPM). Please retry in 7s", False),
    ("Quota exceeded for metric ...PerMinute... retry in 51s", False),
])
async def test_a_limit_a_wait_does_not_lift_is_marked_permanent(
        llm, fake_litellm, message, permanent):
    fake_litellm.raises = RateLimitError_(message)
    with pytest.raises(RateLimitError) as err:
        await llm.complete(resolved(llm), [])
    assert err.value.permanent is permanent


async def test_the_retry_after_header_wins_over_the_text(llm, fake_litellm):
    class Response:
        headers = {"retry-after": "12"}

    exc = RateLimitError_("please retry in 99s")
    exc.response = Response()
    fake_litellm.raises = exc
    with pytest.raises(RateLimitError) as err:
        await llm.complete(resolved(llm), [])
    assert err.value.retry_after == 12.0


def test_importing_servers_does_not_load_litellm():
    code = ("import sys, mymcps.image.server, mymcps.video.server, "
            "mymcps.audio.server; sys.exit(1 if 'litellm' in sys.modules else 0)")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_the_audio_server_does_not_load_pillow():
    """Only the servers that return images install pillow (the `image` and `video` extras)."""
    code = "import sys, mymcps.audio.server; sys.exit(1 if 'PIL' in sys.modules else 0)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_real_litellm_import_is_silent_on_stdout():
    code = ("from mymcps.core.llm import LLMClient; c = LLMClient(); "
            "m = 'gemini/gemini-2.5-flash'; c.get_vendor(m); c.table_entry(m)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def _called_functions() -> set[str]:
    """The LiteLLM functions named in the callbacks handed to ``llm.call``, anywhere in the
    package, whatever the callback's parameter is called."""
    names: set[str] = set()
    for path in Path(mymcps.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "call"
                    and ast.unparse(node.func.value).endswith("llm")):
                continue
            callback = node.args[1]
            assert isinstance(callback, ast.Lambda), f"{path}: write the callback as a lambda"
            bound = callback.args.args[0].arg
            found = {part.attr for part in ast.walk(callback.body)
                     if isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name)
                     and part.value.id == bound}
            assert found, f"{path}: no LiteLLM function found in the callback"
            names |= found
    return names


def test_every_litellm_function_the_servers_call_exists():
    """A misspelt name would only fail when the tool is used."""
    names = _called_functions()
    assert names == {"aimage_generation", "aimage_edit", "atranscription"}
    code = (f"import sys, litellm; sys.exit(any(not callable(getattr(litellm, n, None)) "
            f"for n in {sorted(names)!r}))")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


class APIConnectionError(Exception):
    pass


TRACEBACK = ("litellm.APIConnectionError: GEMINI_API_KEY is not set\n"
             "Traceback (most recent call last):\n  File \"x.py\", line 1, in f\n    boom()")


async def test_a_missing_key_reported_as_a_connection_error_becomes_an_auth_error(
        llm, fake_litellm):
    fake_litellm.raises = APIConnectionError(TRACEBACK)
    with pytest.raises(AuthError) as err:
        await generate(llm, resolved(llm, "gemini/gemini-3.1-flash-image"), "a cat")
    assert "Traceback" not in str(err.value) and "x.py" not in str(err.value)


async def test_a_missing_key_points_at_the_config_file_before_the_environment_variable(
        llm, fake_litellm):
    """A bundle never receives system environment variables, so the file comes first."""
    fake_litellm.raises = APIConnectionError("GEMINI_API_KEY is not set")
    with pytest.raises(AuthError) as err:
        await llm.complete(resolved(llm, "gemini/gemini-3.1-flash-image"), [])
    message = str(err.value)
    assert "[providers.gemini]" in message and "GEMINI_API_KEY environment variable" in message
    assert message.index("[providers.gemini]") < message.index("environment variable")


async def test_a_missing_key_names_the_providers_variable_when_it_has_one(llm, fake_litellm):
    fake_litellm.raises = APIConnectionError("LOCAL_KEY api_key is not set")
    model = resolved(llm, "openai/x", provider=ProviderSpec(vendor="openai", api_key="k"))
    with pytest.raises(AuthError, match="provider `p`"):
        await llm.complete(model, [])


async def test_other_errors_lose_an_embedded_traceback_too(llm, fake_litellm):
    fake_litellm.raises = APIConnectionError(
        "connection refused\nTraceback (most recent call last):\n  File \"x.py\"")
    with pytest.raises(ProviderError) as err:
        await llm.complete(resolved(llm), [])
    assert str(err.value).endswith("connection refused")
    assert not isinstance(err.value, AuthError)


# ── responses come back as plain values, whether LiteLLM gave objects or dicts ────────────

async def test_complete_returns_the_stripped_text(llm, fake_litellm):
    m = resolved(llm, "gemini/gemini-2.5-flash")
    fake_litellm.response = completion_response("  hi  ")
    assert await llm.complete(m, []) == "hi"
    fake_litellm.response = {"choices": [{"message": {"content": "from a dict"}}]}
    assert await llm.complete(m, []) == "from a dict"
    fake_litellm.response = completion_response(None)
    assert await llm.complete(m, []) == ""


@pytest.mark.parametrize("answer, expected", [
    ("thoughtThe first sentence starts at 00:00.", "The first sentence starts at 00:00."),
    ("thought**Bold** start", "**Bold** start"),
    ("thought[00:00] starts", "[00:00] starts"),
    ("thought experiments are fun", "thought experiments are fun"),
    ("thoughtful answer", "thoughtful answer"),
    ("I thoughtThe", "I thoughtThe"),
    ("thought", "thought"),
])
async def test_geminis_glued_thought_prefix_is_removed(llm, fake_litellm, answer, expected):
    fake_litellm.response = completion_response(answer)
    assert await llm.complete(resolved(llm, "gemini/gemini-3.8-flash"), []) == expected


async def test_the_thought_prefix_is_only_removed_for_gemini(llm, fake_litellm):
    fake_litellm.response = completion_response("thoughtThe")
    assert await llm.complete(resolved(llm, "openai/gpt-4o-audio-preview"), []) == "thoughtThe"


async def test_complete_without_a_choice_is_a_provider_error(llm, fake_litellm):
    m = resolved(llm, "gemini/gemini-2.5-flash")
    for bad in ({"choices": []}, {}, None):
        fake_litellm.response = bad or {"ok": 1}
        with pytest.raises(ProviderError, match="returned no answer"):
            await llm.complete(m, [])


def test_get_field_reads_objects_and_dicts():
    for answer in (SimpleNamespace(data=[1]), {"data": [1]}):
        assert get_field(answer, "data") == [1]
        assert get_field(answer, "missing") is None


async def test_upload_returns_the_file_id_or_fails(llm, fake_litellm):
    m = resolved(llm, "gemini/gemini-2.5-flash")
    fake_litellm.response = {"id": "files/abc"}
    assert await llm.upload_file(m, b"f") == "files/abc"
    fake_litellm.response = {"name": "no id"}
    with pytest.raises(ProviderError, match="no file id"):
        await llm.upload_file(m, b"f")


@pytest.mark.parametrize("answer, expected", [
    (SimpleNamespace(status="uploaded", status_details=None), FileState("processing")),
    (SimpleNamespace(status="processed", status_details=None), FileState("active")),
    (SimpleNamespace(status="error", status_details="bad codec"),
     FileState("failed", "bad codec")),
    ({"status": "processed"}, FileState("active")),
    ({"status": "error", "status_details": ""}, FileState("failed")),
    ({"id": "files/abc"}, FileState("processing")),
])
async def test_the_state_of_an_uploaded_file_comes_back_as_a_value(
        llm, fake_litellm, answer, expected):
    m = resolved(llm, "gemini/gemini-2.5-flash")
    fake_litellm.response = answer
    assert await llm.file_state(m, "files/abc") == expected
    name, kw = fake_litellm.calls[0]
    assert name == "afile_retrieve"
    assert kw["file_id"] == "files/abc" and kw["custom_llm_provider"] == "gemini"


# ── shutdown ─────────────────────────────────────────────────────────────


async def test_closing_never_loads_litellm_and_does_nothing_for_a_fake(llm, fake_litellm):
    await llm.aclose()
    assert fake_litellm.calls == []


async def test_closing_runs_litellms_cleanup_once_it_is_loaded(monkeypatch):
    import litellm.llms.custom_httpx.async_client_cleanup as cleanup

    from mymcps.core.llm import LLMClient

    closed = []

    async def fake_cleanup():
        closed.append(True)

    monkeypatch.setattr(cleanup, "close_litellm_async_clients", fake_cleanup)
    client = LLMClient()
    client._loaded = object()               # as if a call had loaded litellm
    await client.aclose()
    assert closed == [True]


async def test_a_failing_cleanup_does_not_fail_the_shutdown(monkeypatch):
    import litellm.llms.custom_httpx.async_client_cleanup as cleanup

    from mymcps.core.llm import LLMClient

    async def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(cleanup, "close_litellm_async_clients", broken)
    client = LLMClient()
    client._loaded = object()
    await client.aclose()
