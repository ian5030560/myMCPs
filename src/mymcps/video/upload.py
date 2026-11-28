"""A video uploaded through a vendor's Files API, for the length of one question.

A video is not usable the moment it is uploaded: the vendor processes it first, and a question
asked too early fails. The upload is always deleted afterwards, also after an error, so videos
do not stay on a vendor's servers.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

from mymcps.core.context import AppContext
from mymcps.core.errors import ModelError, ProviderError

from .prepare import PreparedVideo

POLL_SECONDS = 2.0          # how often the state of the file is asked for
ACTIVE_TIMEOUT = 300.0      # how long to wait for the vendor to finish processing

log = logging.getLogger(__name__)


async def _pause(seconds: float) -> None:
    # A named function so tests can replace the wait without patching asyncio itself.
    await asyncio.sleep(seconds)


@contextlib.asynccontextmanager
async def uploaded(ctx: AppContext, resolved, video: PreparedVideo) -> AsyncIterator[dict]:
    """The message part that refers to the uploaded video, once the vendor can use it."""
    with video.path.open("rb") as handle:
        file_id = await ctx.llm.upload_file(resolved, handle)
    try:
        await _wait_until_active(ctx, resolved, file_id)
        yield {"type": "file", "file": {"file_id": file_id, "format": video.mime}}
    finally:
        await _delete(ctx, resolved, file_id)


async def _wait_until_active(ctx: AppContext, resolved, file_id: str) -> None:
    waited = 0.0
    while True:
        file = await ctx.llm.file_state(resolved, file_id)
        if file.state == "active":
            return
        if file.state == "failed":
            reason = f": {file.detail}" if file.detail else "."
            raise ProviderError(f"{resolved.model}: the vendor could not process the video{reason}")
        if waited >= ACTIVE_TIMEOUT:
            raise ProviderError(
                f"{resolved.model}: the uploaded video was not ready after "
                f"{ACTIVE_TIMEOUT / 60:.0f} minutes. Use a shorter range with `start` and `end`.")
        await _pause(POLL_SECONDS)
        waited += POLL_SECONDS


async def _delete(ctx: AppContext, resolved, file_id: str) -> None:
    """Leave nothing behind at the vendor. A failure here must not lose the answer."""
    try:
        await ctx.llm.delete_file(resolved, file_id)
    except ModelError as exc:
        log.warning("could not delete the uploaded video %s: %s", file_id, exc)
