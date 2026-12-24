"""The transcription call, which only the audio server makes, and what it gives back."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, NamedTuple

from mymcps.core.llm import LLMClient
from mymcps.core.models import ResolvedModel
from mymcps.core.responses import get_field


class Segment(NamedTuple):
    """A short timed piece of transcript, as a model returns it or as words are grouped."""

    start: float        # seconds
    text: str


@dataclass(frozen=True)
class Word:
    start: float
    end: float | None
    text: str


@dataclass(frozen=True)
class Transcription:
    text: str                                               # stripped; may be empty
    segments: list[Segment] = field(default_factory=list)   # timed sentences, if given
    words: list[Word] = field(default_factory=list)         # timed words, if given


def transcription_from(response: Any) -> Transcription:
    segments = []
    for item in get_field(response, "segments") or []:
        start, text = get_field(item, "start"), (get_field(item, "text") or "").strip()
        if start is not None and text:
            segments.append(Segment(float(start), text))
    words = []
    for item in get_field(response, "words") or []:
        start, end = get_field(item, "start"), get_field(item, "end")
        text = get_field(item, "word") or get_field(item, "text") or ""
        if start is not None and text.strip():
            words.append(Word(float(start), None if end is None else float(end), text))
    return Transcription((get_field(response, "text") or "").strip(), segments, words)


async def transcribe(llm: LLMClient, model: ResolvedModel, file: Any, **kw: Any) -> Transcription:
    return transcription_from(await llm.call(
        model, lambda lib: lib.atranscription(file=file, **kw)))
