"""The model calls only the image server makes, and what they give back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mymcps.core.llm import LLMClient
from mymcps.core.models import ResolvedModel
from mymcps.core.responses import get_field


@dataclass(frozen=True)
class GeneratedImage:
    b64: str | None = None
    url: str | None = None


def images_from(response: Any) -> list[GeneratedImage]:
    return [GeneratedImage(get_field(item, "b64_json") or None, get_field(item, "url") or None)
            for item in get_field(response, "data") or []]


async def generate_images(llm: LLMClient, model: ResolvedModel, prompt: str,
                          **kw: Any) -> list[GeneratedImage]:
    return images_from(await llm.call(
        model, lambda lib: lib.aimage_generation(prompt=prompt, **kw)))


async def edit_images(llm: LLMClient, model: ResolvedModel, image: Any, prompt: str,
                      **kw: Any) -> list[GeneratedImage]:
    return images_from(await llm.call(
        model, lambda lib: lib.aimage_edit(image=image, prompt=prompt, **kw)))
