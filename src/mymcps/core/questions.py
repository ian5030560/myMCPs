"""One question about one whole media file, answered by a model that reads it (ADR 0009).

Listening to a recording and watching a video run the same steps; the base class owns their order
and each server fills in what differs. The core names no server (ADR 0004).

The steps come in two halves (ADR 0010): checking, which fails in the tool call, and answering,
which a job may run later. ``ask()`` does both at once; ``plan()`` checks and returns the job's
``Plan``. A subclass that only gives ``prepare`` is checked while answering, so it can ``ask()``
but not ``plan()``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Protocol

from .abilities import CHAT
from .context import AppContext
from .errors import (
    ContextTooLongError,
    InputError,
    ModelError,
    ProviderError,
    UnsupportedCapabilityError,
)
from .jobs import Plan, fingerprint
from .timing import cite_request, move_cited_times

if TYPE_CHECKING:
    from .models import ResolvedModel

MB = 1_000_000              # decimal megabytes, as in the vendor limit tables

# An uploaded file is not usable the moment it is uploaded: the vendor processes it first, and a
# question asked too early fails (LiteLLM's upload returns before that).
POLL_SECONDS = 2.0          # how often the state of an uploaded file is asked for
ACTIVE_TIMEOUT = 300.0      # how long to wait for the vendor to finish processing it

log = logging.getLogger(__name__)


async def _pause(seconds: float) -> None:
    # A named function so tests can replace the wait without patching asyncio itself.
    await asyncio.sleep(seconds)


class MediaTooLong(InputError):
    """The range asked for is longer than the vendor's ``max_seconds``; raised while preparing.
    :class:`MediaQuestion` rewords it with the vendor and the way forward."""

    def __init__(self, seconds: float, limit: float):
        super().__init__(f"{_length(seconds)} is over the {_length(limit)} one request takes.")
        self.seconds = seconds
        self.limit = limit


def _length(seconds: float) -> str:
    if seconds >= 3600:
        return f"{seconds / 3600:.1f} hours"
    if seconds >= 60:
        return f"{seconds / 60:.1f} minutes"
    return f"{seconds:.0f} seconds"


@dataclass
class PreparedMedia:
    """A file ready to send: checked, cut to the range asked for, compressed when needed."""

    path: Path          # the file to send (removed when the preparing context exits, if a copy)
    mime: str
    size: int           # bytes of `path`
    offset: float       # seconds into the original where this file starts
    duration: float     # seconds of media in `path`


@dataclass(frozen=True)
class MediaLimits:
    """What a vendor takes in one question. A limit that is not set is unknown: nothing is
    refused for it."""

    inline_bytes: int | None = None     # largest file sent inside a chat request
    files_api: bool = False             # a bigger file can be uploaded and referenced instead
    max_bytes: int | None = None        # largest file the Files API takes
    max_seconds: float | None = None    # longest media one prompt takes


class OpenedMedia(Protocol):
    """A file that has been checked and is kept until :meth:`close` (a download, say), so the
    question can be asked later, in a job."""

    start: float        # the range asked for, in seconds into the file
    end: float

    def close(self) -> None: ...

    async def sha256(self) -> str: ...


@dataclass
class _Deferred:
    """What ``open`` gives when a subclass only implements ``prepare``: nothing is checked until
    the question is asked."""

    source: str
    start: Any
    end: Any

    def close(self) -> None:
        pass

    async def sha256(self) -> str:
        raise NotImplementedError("this question checks its file only while answering, so it "
                                  "cannot run as a job")


@dataclass
class _Question:
    """A question that has been checked and not yet asked."""

    resolved: ResolvedModel
    limits: MediaLimits
    text: str           # the prompt, with the request for cited times when asked for
    timestamps: bool
    opened: OpenedMedia


class MediaQuestion(ABC):
    """Ask a model one question about one media file; subclasses give the hooks."""

    purpose: ClassVar[str]      # the server's purpose whose model answers
    ability: ClassVar[str]      # what that model must read, besides chat
    noun: ClassVar[str]         # what the file is called in messages: "recording", "video"
    tool: ClassVar[str]         # the tool that asks, part of a job's fingerprint (``plan`` only)
    advice: ClassVar[str]       # the way forward when the file is too long or too big

    def __init__(self, ctx: AppContext):
        self._ctx = ctx

    async def ask(self, source: str, prompt: str, *, start=None, end=None,
                  timestamps: bool = False, model: str | None = None) -> str:
        """Check and answer in one go, returning the text."""
        question = await self._check(source, prompt, start, end, timestamps, model)
        try:
            return await self._answer(question)
        finally:
            question.opened.close()

    async def plan(self, source: str, prompt: str, *, start=None, end=None,
                   timestamps: bool = False, model: str | None = None) -> Plan:
        """Everything that can fail before the paid call fails here; the plan's job prepares,
        uploads, asks, saves the answer as ``answer-*.txt`` and returns its path."""
        self._ctx.outputs.check_writable()      # before the paid call, not after it
        question = await self._check(source, prompt, start, end, timestamps, model)
        opened = question.opened
        try:
            digest = await opened.sha256()
        except BaseException:
            opened.close()
            raise
        # The range as seconds, so 1:00 and 60 are the same request; the bytes, so the same file
        # by another path or URL is too.
        key = fingerprint(self.tool, question.resolved.model, opened.start, opened.end, prompt,
                          timestamps, digest)

        async def run() -> list[Path]:
            try:
                answer = await self._answer(question)
            finally:
                opened.close()
            return [self._ctx.outputs.save(answer.encode("utf-8"), "txt", prefix="answer")]

        return Plan(key, run, discard=opened.close)

    async def _check(self, source, prompt, start, end, timestamps, model) -> _Question:
        resolved = self._ctx.models.resolve(self.purpose, model)
        if resolved.supports(CHAT) is False or resolved.supports(self.ability) is False:
            raise UnsupportedCapabilityError(self.cannot_read(resolved))   # an unknown one is tried
        limits = self.limits_for(resolved.vendor)
        text = prompt + (cite_request(self.noun) if timestamps else "")
        try:
            opened = await self.open(source, start, end, limits)
        except MediaTooLong as exc:
            raise self._too_long(resolved, exc) from exc
        return _Question(resolved, limits, text, timestamps, opened)

    async def _answer(self, question: _Question) -> str:
        resolved, limits = question.resolved, question.limits
        try:
            async with self.prepared(question.opened, limits) as media:
                async with self._attached(resolved, media, limits) as part:
                    reply = await self._complete(resolved, question.text, part, media, limits)
                offset = media.offset
        except MediaTooLong as exc:
            raise self._too_long(resolved, exc) from exc
        except ContextTooLongError as exc:
            # How long is too long depends on the model and the content, so the provider's own
            # words are kept and the way forward added after them.
            raise ContextTooLongError(f"{exc} {self.advice}") from exc
        if not reply:
            raise ProviderError(f"{resolved.model} returned an empty answer.")
        if question.timestamps:
            return move_cited_times(reply, offset, resolved.model)
        return reply

    def _too_long(self, resolved, exc: MediaTooLong) -> InputError:
        return InputError(
            f"The {self.noun} is {_length(exc.seconds)} long, over the {_length(exc.limit)} "
            f"{resolved.vendor} takes in one request. {self.advice}")

    async def _complete(self, resolved, question: str, part: dict, media: PreparedMedia,
                        limits: MediaLimits) -> str:
        try:
            return await self._ctx.llm.complete(resolved, [{"role": "user", "content": [
                {"type": "text", "text": question}, part]}])
        except ProviderError as exc:
            if not _sent_oversized(media, limits):
                raise
            # LiteLLM has no reliable mark for "request too large" (ADR 0009), so the vendor's
            # words are kept and the way forward is offered on a condition.
            raise ProviderError(
                f"{exc} The {self.noun} was sent inline at {media.size / MB:.1f} MB, over the "
                f"{limits.inline_bytes / MB:g} MB {resolved.vendor} is listed as taking, with no "
                f"Files API to upload it. If the error is about size: {self.advice}") from exc

    @contextlib.asynccontextmanager
    async def _attached(self, resolved, media: PreparedMedia,
                        limits: MediaLimits) -> AsyncIterator[dict]:
        """The message part that carries ``media``: inline when small, else uploaded.

        An upload is always deleted on exit, also after an error, so nothing stays at the vendor.
        """
        if (limits.inline_bytes is None or media.size <= limits.inline_bytes
                or not limits.files_api):
            yield self.inline_part(media)       # with no way to upload, the vendor decides
            return
        if limits.max_bytes is not None and media.size > limits.max_bytes:
            raise InputError(
                f"The {self.noun} is {media.size / MB:.0f} MB, over the "
                f"{limits.max_bytes / MB:.0f} MB {resolved.vendor} takes. {self.advice}")
        with media.path.open("rb") as handle:
            file_id = await self._ctx.llm.upload_file(resolved, handle)
        try:
            await self._wait_until_active(resolved, file_id)
            yield {"type": "file", "file": {"file_id": file_id, "format": media.mime}}
        finally:
            await self._delete(resolved, file_id)

    async def _wait_until_active(self, resolved, file_id: str) -> None:
        waited = 0.0
        while True:
            file = await self._ctx.llm.file_state(resolved, file_id)
            if file.state == "active":
                return
            if file.state == "failed":
                reason = f": {file.detail}" if file.detail else "."
                raise ProviderError(
                    f"{resolved.model}: the vendor could not process the {self.noun}{reason}")
            if waited >= ACTIVE_TIMEOUT:
                raise ProviderError(
                    f"{resolved.model}: the uploaded {self.noun} was not ready after "
                    f"{ACTIVE_TIMEOUT / 60:.0f} minutes. {self.advice}")
            log.info("the uploaded %s %s is not ready yet (%s); asking again in %g s",
                     self.noun, file_id, file.state, POLL_SECONDS)
            await _pause(POLL_SECONDS)
            waited += POLL_SECONDS

    async def _delete(self, resolved, file_id: str) -> None:
        """Leave nothing behind at the vendor. A failure here must not lose the answer."""
        try:
            await self._ctx.llm.delete_file(resolved, file_id)
        except ModelError as exc:
            log.warning("could not delete the uploaded %s %s: %s", self.noun, file_id, exc)

    # ── hooks ─────────────────────────────────────────────────────────────────────────────
    @abstractmethod
    def cannot_read(self, resolved) -> str:
        """The error when the model is known not to read this kind of media."""

    @abstractmethod
    def limits_for(self, vendor: str) -> MediaLimits:
        """The vendor's limits for this kind of media."""

    async def open(self, source: str, start, end, limits: MediaLimits) -> OpenedMedia:
        """Resolve and check ``source`` and the range: everything that can fail on the input.
        A range over ``limits.max_seconds`` raises :class:`MediaTooLong`. The caller closes it.

        Override it together with :meth:`prepared` to run as a job; by default nothing is checked
        here and :meth:`prepare` does it all while answering."""
        return _Deferred(source, start, end)

    def prepared(self, opened, limits: MediaLimits) -> AbstractAsyncContextManager[PreparedMedia]:
        """The file ``open`` checked, cut and compressed to send; copies are removed on exit."""
        return self.prepare(opened.source, opened.start, opened.end, limits)

    def prepare(self, source: str, start, end,
                limits: MediaLimits) -> AbstractAsyncContextManager[PreparedMedia]:
        """Resolve, check and cut ``source`` in one step, for a subclass that does not override
        :meth:`open` and :meth:`prepared`. A range over ``limits.max_seconds`` raises
        :class:`MediaTooLong`."""
        raise NotImplementedError

    @abstractmethod
    def inline_part(self, media: PreparedMedia) -> dict:
        """The message part that carries ``media`` inside the request."""


def _sent_oversized(media: PreparedMedia, limits: MediaLimits) -> bool:
    """Whether ``media`` went inline although it is over the vendor's inline limit."""
    return (limits.inline_bytes is not None and media.size > limits.inline_bytes
            and not limits.files_api)
