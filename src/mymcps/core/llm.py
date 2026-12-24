"""Thin wrapper around LiteLLM. This is the ONLY module that imports ``litellm``.

LiteLLM is imported lazily (importing a server, ``list_tools`` and a server with no model
configured never pay for it; the startup purpose check does when a model is configured) and with
stdout redirected to stderr so nothing can corrupt the stdio MCP transport.
"""

from __future__ import annotations

import contextlib
import importlib
import logging
import os
import re
import sys
from collections.abc import Awaitable, Callable, Iterator
from typing import TYPE_CHECKING, Any, TypeVar

from .abilities import TableEntry
from .errors import (
    AuthError,
    ContextTooLongError,
    ModelError,
    ModelNotFoundError,
    ProviderError,
    RateLimitError,
)
from .responses import FileState, completion_text, file_id_from, file_state_from
from .vendors import STANDARD_KEY_VARS

if TYPE_CHECKING:
    from .models import ResolvedModel

log = logging.getLogger(__name__)

T = TypeVar("T")

# LiteLLM reports a missing key as APIConnectionError("GEMINI_API_KEY is not set"), not as an
# authentication error, so it is recognised by its message.
_KEY_MISSING = re.compile(r"api[_ ]?key.{0,40}(not set|missing|not provided|required)", re.I)

# LiteLLM exception class name -> (our error, hint)
_ERROR_MAP = {
    "AuthenticationError": (AuthError, "Check the API key for this provider."),
    "PermissionDeniedError": (AuthError, "The API key lacks permission for this model."),
    "NotFoundError": (ModelNotFoundError, "Check the model name."),
    "RateLimitError": (RateLimitError, "Rate limit or quota exceeded; retry later."),
    # A subclass of BadRequestError in LiteLLM; the provider's own words say how far over it was.
    "ContextWindowExceededError": (ContextTooLongError, "The input is too long for one request."),
}


# Paid model calls (images, questions, transcriptions) can be slow, never unbounded, and never
# retried behind our back: a retry the vendor bills is a second call the agent knows nothing
# about. A model's `extra` settings may override. Waiting out a rate limit is the caller's job.
_MODEL_CALL = {"timeout": 600, "max_retries": 0}


def _model_call(model: ResolvedModel, kw: dict[str, Any]) -> dict[str, Any]:
    return {**_MODEL_CALL, **model.call_kwargs(), **kw}


class BoundLiteLLM:
    """LiteLLM as a callback of :meth:`LLMClient.call` sees it: every function called through it
    already carries the model, the call defaults and the provider settings."""

    def __init__(self, module: Any, model: ResolvedModel):
        self._module = module
        self._model = model

    def __getattr__(self, name: str) -> Callable[..., Any]:
        function = getattr(self._module, name)

        def call(**kw: Any) -> Any:
            return function(model=self._model.model, **_model_call(self._model, kw))

        return call


class LLMClient:
    def __init__(self, module: Any | None = None):
        self._injected = module
        self._loaded: Any | None = None

    # ── lazy import ──────────────────────────────────────────────────────
    @property
    def _module(self) -> Any:
        if self._injected is not None:
            return self._injected
        if self._loaded is None:
            os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
            os.environ.setdefault("LITELLM_TELEMETRY", "False")
            with contextlib.redirect_stdout(sys.stderr):
                mod = importlib.import_module("litellm")
            mod.suppress_debug_info = True
            for name in ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy", "litellm"):
                lg = logging.getLogger(name)
                lg.handlers = [logging.StreamHandler(sys.stderr)]
                lg.propagate = False
            self._loaded = mod
        return self._loaded

    async def aclose(self) -> None:
        """Close the HTTP connections LiteLLM kept open, while the event loop still runs.

        Left open, they are closed after the loop is gone and asyncio prints "Fatal error on SSL
        transport ... Event loop is closed" to stderr. Does nothing when LiteLLM was never
        loaded (and never loads it), or for an injected module.
        """
        if self._loaded is None:
            return
        try:
            from litellm.llms.custom_httpx.async_client_cleanup import close_litellm_async_clients
            with contextlib.redirect_stdout(sys.stderr):
                await close_litellm_async_clients()
        except Exception as exc:        # a failed cleanup must never fail the shutdown
            log.debug("could not close LiteLLM's HTTP clients: %s", exc)

    # ── introspection ────────────────────────────────────────────────────
    def get_vendor(self, model: str) -> str:
        """The vendor LiteLLM routes a model string to (for names without a ``vendor/`` prefix)."""
        try:
            return self._module.get_llm_provider(model)[1]
        except Exception:
            return model.split("/", 1)[0] if "/" in model else "unknown"

    def table_entry(self, model: str) -> TableEntry | None:
        """What LiteLLM's model table says about ``model``, or None if it is not in the table.

        The table is read directly because LiteLLM's ``supports_*`` helpers answer "no" for models
        they do not know. OpenAI models are listed without their ``openai/`` prefix.
        """
        try:
            table = self._module.model_cost
            entry = table.get(model)
            if entry is None and model.startswith("openai/"):
                entry = table.get(model.removeprefix("openai/"))
        except Exception:
            return None
        if not isinstance(entry, dict):
            return None
        return TableEntry(mode=entry.get("mode"), vision=bool(entry.get("supports_vision")),
                          audio_input=bool(entry.get("supports_audio_input")))

    # ── calls ────────────────────────────────────────────────────────────
    async def call(self, model: ResolvedModel,
                   request: Callable[[BoundLiteLLM], Awaitable[T]]) -> T:
        """Run a server's own model call (ADR 0011) and return what ``request`` returns.

        ``request`` should only call LiteLLM: every exception it raises that is not already a
        model error is reported as the provider's. Read the answer after this returns.
        """
        with self._guard(model):
            return await request(BoundLiteLLM(self._module, model))

    async def complete(self, model: ResolvedModel, messages: list[dict], **kw: Any) -> str:
        """The answer text (stripped; empty when the model said nothing)."""
        with self._guard(model):
            response = await self._module.acompletion(
                model=model.model, messages=messages, **_model_call(model, kw))
        text = completion_text(response)
        if text is None:
            raise ProviderError(f"{model.model} returned no answer.")
        if model.vendor == "gemini":
            text = _GEMINI_THOUGHT.sub("", text, count=1)
        return text

    async def upload_file(self, model: ResolvedModel, file: Any, purpose: str = "user_data",
                          **kw: Any) -> str:
        """Upload ``file`` to the vendor and return its id."""
        with self._guard(model):
            response = await self._module.acreate_file(
                file=file, purpose=purpose, custom_llm_provider=model.vendor,
                **model.call_kwargs(), **kw)
        file_id = file_id_from(response)
        if not file_id:
            raise ProviderError(f"{model.model}: the upload returned no file id.")
        return file_id

    async def file_state(self, model: ResolvedModel, file_id: str, **kw: Any) -> FileState:
        """Whether an uploaded file is usable yet (a video is not, until the vendor has
        processed it)."""
        with self._guard(model):
            response = await self._module.afile_retrieve(
                file_id=file_id, custom_llm_provider=model.vendor, **model.call_kwargs(), **kw)
        return file_state_from(response)

    async def delete_file(self, model: ResolvedModel, file_id: str, **kw: Any) -> None:
        """Remove a file uploaded with :meth:`upload_file` from the vendor."""
        with self._guard(model):
            await self._module.afile_delete(
                file_id=file_id, custom_llm_provider=model.vendor, **model.call_kwargs(), **kw)

    # ── error translation ────────────────────────────────────────────────
    @contextlib.contextmanager
    def _guard(self, model: ResolvedModel) -> Iterator[None]:
        try:
            yield
        except ModelError:
            raise
        except Exception as exc:
            raise self._translate_error(exc, model) from exc

    @staticmethod
    def _translate_error(exc: Exception, model: ResolvedModel) -> ModelError:
        text = _short(exc)
        for cls in type(exc).__mro__:
            if cls.__name__ in _ERROR_MAP:
                err_cls, hint = _ERROR_MAP[cls.__name__]
                break
        else:
            if not _KEY_MISSING.search(text):
                return ProviderError(f"{model.model}: {text}")
            err_cls, hint = _ERROR_MAP["AuthenticationError"]
        if err_cls is AuthError:
            if model.provider.api_key:
                hint = f"Check the api_key of provider `{model.provider.name}`."
            elif model.provider.key_variable:
                hint = (f"Write the key itself as the api_key of provider "
                        f"`{model.provider.name}` in your config file, or set the "
                        f"{model.provider.key_variable} environment variable it names.")
            elif model.vendor in STANDARD_KEY_VARS:
                hint = (f"Set api_key under [providers.{model.vendor}] in your config file, "
                        f"or the {STANDARD_KEY_VARS[model.vendor]} environment variable.")
        error = err_cls(f"{model.model}: {text} ({hint})")
        if isinstance(error, RateLimitError):
            error.retry_after = _retry_after(exc, text)
            error.permanent = bool(_HARD_LIMIT.search(text))
        return error


# Gemini's answer text sometimes starts with the literal word "thought" glued to the first word
# ("thoughtThe first sentence…"), in a single part that is not marked as a thought: the API
# itself sends it (audio-manual-findings 06). Only that glued form is removed, so an answer that
# really begins with "thought" ("thought experiments…", "thoughtful") is left alone.
_GEMINI_THOUGHT = re.compile(r"^thought(?=[A-Z0-9*\[(\"'#_])")

# A limit that a wait does not lift: OpenAI's "insufficient_quota" (no credit, "check your plan
# and billing details") and Gemini's per-day quotas ("...PerDay...").
_HARD_LIMIT = re.compile(r"insufficient_quota|billing|per[\s_-]?day|daily", re.I)

_UNIT = r"ms|hours?|h|minutes?|min|m|seconds?|sec|s"
_RETRY_HINT = re.compile(
    rf"retry(?:ing)?\s+(?:in|after)\s+((?:\d+(?:\.\d+)?\s*(?:(?:{_UNIT})(?![a-z]))?\s*)+)", re.I)
_AMOUNT = re.compile(rf"(\d+(?:\.\d+)?)\s*(?:({_UNIT})(?![a-z]))?", re.I)
_SECONDS_PER = {"ms": 0.001, "h": 3600.0, "m": 60.0, "s": 1.0}


def _retry_after(exc: Exception, text: str) -> float | None:
    """The wait a provider asked for: a ``Retry-After`` header, else "retry in 51s" in the text."""
    headers = getattr(getattr(exc, "response", None), "headers", None)
    try:
        value = headers.get("retry-after") if headers is not None else None
        if value is not None:
            return max(float(value), 0.0)
    except (TypeError, ValueError, AttributeError):
        pass
    found = _RETRY_HINT.search(text)
    if not found:
        return None
    # "51s", "1.5 seconds", "1500ms", "2 minutes", "1m30s": every amount counts, a bare number is
    # seconds.
    total = 0.0
    for number, unit in _AMOUNT.findall(found.group(1)):
        key = "ms" if unit.lower() == "ms" else (unit[:1].lower() or "s")
        total += float(number) * _SECONDS_PER[key]
    return total


def _short(exc: Exception, limit: int = 500) -> str:
    """The message for the agent: LiteLLM sometimes embeds a whole traceback in it, which is
    noise (and would be cut off mid-line), so only the text before it is kept."""
    text = str(exc).split("Traceback (most recent call last)")[0].strip()
    text = text or type(exc).__name__
    return text if len(text) <= limit else text[:limit] + "…"
