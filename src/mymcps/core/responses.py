"""Reading LiteLLM's answers.

LiteLLM answers with objects or with dicts, depending on the vendor and the version.
:func:`get_field` reads either, so a server turns an answer into its own types without handling
both shapes. The rest is what the calls kept in :class:`~mymcps.core.llm.LLMClient` give back.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FileState:
    """Where an uploaded file is: ``processing``, ``active`` (usable) or ``failed``."""

    state: str
    detail: str | None = None


def get_field(obj: Any, name: str) -> Any:
    """``name`` of an answer or a part of one, object or dict; None when it is not there."""
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def completion_text(response: Any) -> str | None:
    """The first choice's text (stripped), or None when the response has no choice."""
    try:
        content = get_field(get_field(get_field(response, "choices")[0], "message"), "content")
    except (IndexError, TypeError):
        return None
    return (content or "").strip()


def file_id_from(response: Any) -> str | None:
    return get_field(response, "id") or None


def file_state_from(response: Any) -> FileState:
    """LiteLLM reports a vendor's file state as an OpenAI-style status: ``processed`` means the
    file is usable (Gemini's ACTIVE) and ``error`` that processing failed (FAILED); anything else
    is still being processed."""
    status = get_field(response, "status")
    if status in ("processed", "active"):
        return FileState("active")
    if status in ("error", "failed"):
        return FileState("failed", get_field(response, "status_details") or None)
    return FileState("processing")
