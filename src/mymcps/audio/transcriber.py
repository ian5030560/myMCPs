"""Speech to text.

A recording that fits one request is sent whole. A longer one is cut into chunks at silence,
each chunk is transcribed, and the times are moved back onto the original recording (ADR 0005).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from pathlib import Path

from mymcps.core.abilities import TRANSCRIPTION
from mymcps.core.context import AppContext
from mymcps.core.errors import (
    FFmpegError,
    ProviderError,
    RateLimitError,
    UnsupportedCapabilityError,
)
from mymcps.core.jobs import Plan, fingerprint
from mymcps.core.models import ResolvedModel
from mymcps.core.questions import PreparedMedia
from mymcps.core.timing import format_time

from . import ffmpeg_ops
from .limits import limits_for
from .planner import plan_chunks
from .prepare import BYTES_PER_SECOND, Recording, compressed, open_recording
from .timestamps import group_words, mark_segments
from .transcription import Segment, Transcription, transcribe

# A chunk is planned to fill this much of what one request carries, leaving room for headers.
SIZE_MARGIN = 0.95
# Where a cut is aimed at, as a share of the longest allowed chunk.
TARGET_SHARE = 0.9
# A rate limit is waited out: as long as the provider asks (capped), and a chunk is sent again at
# most this many times before it counts as failed.
RATE_LIMIT_RETRIES = 5
DEFAULT_WAIT = 30.0
MAX_WAIT = 120.0

log = logging.getLogger(__name__)


async def _pause(seconds: float) -> None:
    # A named function so tests can replace the wait without patching asyncio itself.
    await asyncio.sleep(seconds)


@dataclass
class _Chunk:
    path: Path
    start: float    # seconds into the prepared audio
    end: float


@dataclass
class _Request:
    """A transcription that has been checked and not yet run."""
    resolved: ResolvedModel
    recording: Recording
    language: str | None
    timestamps: bool


class Transcriber:
    def __init__(self, ctx: AppContext):
        self._ctx = ctx

    async def transcribe(self, source: str, *, start=None, end=None, language: str | None = None,
                         timestamps: bool = False, model: str | None = None) -> str:
        """Check and transcribe in one go, returning the text (tests, other callers)."""
        request = await self._check(source, start, end, language, timestamps, model)
        try:
            return await self._text(request)
        finally:
            request.recording.close()

    async def plan(self, source: str, *, start=None, end=None, language: str | None = None,
                   timestamps: bool = False, model: str | None = None) -> Plan:
        """Everything that can fail before the paid call fails here; the plan's job compresses,
        splits, transcribes, saves the text as ``transcript-*.txt`` and returns its path."""
        self._ctx.outputs.check_writable()      # before the paid call, not after it
        request = await self._check(source, start, end, language, timestamps, model)
        recording = request.recording
        try:
            digest = await recording.sha256()
        except BaseException:
            recording.close()
            raise
        # The range as seconds, so 1:00 and 60 are the same request; the bytes, so the same
        # recording by another path or URL is too.
        key = fingerprint("transcribe_audio", request.resolved.model, recording.start,
                          recording.end, language, timestamps, digest)

        async def run() -> list[Path]:
            try:
                text = await self._text(request)
            finally:
                recording.close()
            return [self._ctx.outputs.save(text.encode("utf-8"), "txt", prefix="transcript")]

        return Plan(key, run, discard=recording.close)

    async def _check(self, source, start, end, language, timestamps, model) -> _Request:
        resolved = self._ctx.models.resolve("transcribe", model)
        if resolved.supports(TRANSCRIPTION) is False:
            raise UnsupportedCapabilityError(
                f"{resolved.model} does not transcribe speech. Set `transcribe_model` to a "
                "transcription model (for example openai/whisper-1).")
        recording = await open_recording(self._ctx, source, start, end)
        return _Request(resolved, recording, language, timestamps)

    async def _text(self, request: _Request) -> str:
        resolved, timestamps = request.resolved, request.timestamps
        kw: dict = {}
        if request.language:
            kw["language"] = request.language
        if timestamps:
            kw.update(_timing_params(resolved.vendor))
        limits = limits_for(resolved.vendor)
        async with compressed(self._ctx, request.recording) as audio:
            seconds = limits.transcribe_seconds
            if timestamps and limits.timed_transcribe_seconds is not None:
                seconds = limits.timed_transcribe_seconds
            chunks = await self._chunks(audio, limits.transcribe_bytes, seconds)
            try:
                parts = await self._run(resolved, chunks, audio, kw, timestamps)
            finally:
                for chunk in chunks:
                    if chunk.path != audio.path:
                        with contextlib.suppress(OSError):
                            chunk.path.unlink()
        if timestamps:
            return mark_segments(parts, audio.offset)
        return "\n".join(text for _, text in parts)

    async def _chunks(self, audio: PreparedMedia, max_bytes: int | None,
                      max_seconds: float | None) -> list[_Chunk]:
        """The whole audio when it fits one request, else chunks cut at silence.

        A request is limited by file size, by duration, or both; a chunk must respect the
        tighter one. A limit that is not known cuts nothing.
        """
        whole = [_Chunk(audio.path, 0.0, audio.duration)]
        over_size = max_bytes is not None and audio.size > max_bytes
        over_duration = max_seconds is not None and audio.duration > max_seconds * SIZE_MARGIN
        if not (over_size or over_duration):
            return whole
        allowed = []
        if max_bytes is not None:
            allowed.append(max_bytes * SIZE_MARGIN / BYTES_PER_SECOND)
        if max_seconds is not None:
            allowed.append(max_seconds * SIZE_MARGIN)
        longest = min(allowed)
        silences = await ffmpeg_ops.detect_silences(self._ctx.ffmpeg, audio.path)
        chunks = plan_chunks(audio.duration, silences, longest * TARGET_SHARE, longest)
        if len(chunks) < 2:
            return whole
        return await self._cut(audio, chunks)

    async def _cut(self, audio: PreparedMedia, chunks: list[tuple[float, float]]) -> list[_Chunk]:
        """``audio`` cut where each of ``chunks`` (start, end) begins, one file per chunk."""
        files = await ffmpeg_ops.split_at(
            self._ctx.ffmpeg, audio.path, [start for start, _ in chunks[1:]])
        if len(files) != len(chunks):
            for file in files:
                with contextlib.suppress(OSError):
                    file.unlink()
            raise FFmpegError(
                f"Cutting the recording gave {len(files)} chunks, expected {len(chunks)}.")
        return [_Chunk(file, start, end)
                for file, (start, end) in zip(files, chunks, strict=True)]

    async def _send(self, resolved, chunk: _Chunk, kw: dict):
        """One request; a rate limit is waited out and the same chunk sent again."""
        for attempt in range(RATE_LIMIT_RETRIES + 1):
            try:
                with chunk.path.open("rb") as handle:
                    return await transcribe(self._ctx.llm, resolved, handle, **kw)
            except RateLimitError as exc:
                if exc.permanent or attempt == RATE_LIMIT_RETRIES:
                    raise           # a daily quota or an empty account is not waited out
                wait = min(exc.retry_after or DEFAULT_WAIT, MAX_WAIT) + 1
                log.warning("Rate limited; sending the same chunk again in %.0f s (%d of %d)",
                            wait, attempt + 1, RATE_LIMIT_RETRIES)
                await _pause(wait)

    async def _run(self, resolved, chunks: list[_Chunk], audio: PreparedMedia, kw: dict,
                   timestamps: bool) -> list[Segment]:
        """The transcript of every chunk, in order; a segment starts in the prepared audio."""
        parts: list[Segment] = []
        failures: list[Exception] = []
        answered = 0
        for index, chunk in enumerate(chunks):
            try:
                response = await self._send(resolved, chunk, kw)
            except ProviderError as exc:
                if len(chunks) == 1:
                    raise
                failures.append(exc)
                parts.append(_hole(chunk, audio.offset, exc))
                continue
            except RateLimitError as exc:
                # The provider keeps refusing: what is done is kept, the rest is marked, and
                # nothing more is sent.
                if len(chunks) == 1 or not answered:
                    raise
                failures.append(exc)
                parts.append(_hole(chunk, audio.offset, exc))
                parts.extend(_hole(rest, audio.offset, "not sent after the rate limit above")
                             for rest in chunks[index + 1:])
                break
            try:
                segments = _segments_of(response, chunk.start, timestamps, resolved.model)
            except UnsupportedCapabilityError as exc:
                # A model that gives no times at the first chunk never will, so that stops here;
                # later on, what the earlier chunks gave is kept and this one is marked.
                if len(chunks) == 1 or not answered:
                    raise
                failures.append(exc)
                parts.append(_hole(chunk, audio.offset, "the answer had no timestamps"))
                continue
            answered += 1
            parts.extend(segments)
        if not answered and len(chunks) > 1:
            raise failures[0]           # nothing was transcribed at all
        return parts


def _hole(chunk: _Chunk, offset: float, reason) -> Segment:
    """Never drop a chunk silently: the hole is marked where it is in the transcript."""
    first, last = (format_time(offset + t) for t in (chunk.start, chunk.end))
    return Segment(chunk.start, f"[not transcribed {first}-{last}: {reason}]")


def _segments_of(answer: Transcription, chunk_start: float, timestamps: bool,
                 model: str) -> list[Segment]:
    """What one answer says, with its times moved to where the chunk starts."""
    if not timestamps:
        return [Segment(chunk_start, answer.text)] if answer.text else []
    lines = answer.segments or group_words(answer.words)
    if not lines and answer.text:
        raise UnsupportedCapabilityError(
            f"{model} returns no timestamps. Call again without `timestamps`, "
            "or set `transcribe_model` to a model that returns them (for example "
            "openai/whisper-1).")
    return [Segment(chunk_start + line.start, line.text) for line in lines]


def _timing_params(vendor: str) -> dict:
    """How each vendor is asked for times (LiteLLM passes these through).

    Gemini's transcription models time every word and ignore ``verbose_json``; the others
    answer ``verbose_json`` with timed segments if they can time anything.
    """
    if vendor == "gemini":
        return {"timestamp_granularities": ["word"]}
    return {"response_format": "verbose_json"}
