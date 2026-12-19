"""Answering a question about a recording. The whole recording goes in one request (ADR 0005);
the steps are the ones every media question shares (ADR 0009).
"""

from __future__ import annotations

import base64

from mymcps.core.abilities import AUDIO_INPUT
from mymcps.core.questions import MediaQuestion, PreparedMedia

from .limits import VendorLimits, limits_for
from .prepare import Recording, compressed, open_recording


class Listener(MediaQuestion):
    purpose = "listen"
    ability = AUDIO_INPUT
    noun = "recording"
    tool = "listen_audio"
    advice = (
        "`listen_audio` never splits a recording, because only you know whether your question "
        "survives being split. Either (1) work through the recording in order with `start` and "
        "`end`, carrying your notes so far into the next `prompt`, or (2) call "
        "`transcribe_audio` first and work from the text.")

    def cannot_read(self, resolved) -> str:
        return (f"{resolved.model} does not accept audio. Set `listen_model` to a chat model "
                "that hears audio (for example gemini/gemini-2.5-flash).")

    def limits_for(self, vendor: str) -> VendorLimits:
        return limits_for(vendor)

    async def open(self, source: str, start, end, limits: VendorLimits) -> Recording:
        return await open_recording(self._ctx, source, start, end,
                                    max_seconds=limits.max_seconds)

    def prepared(self, opened: Recording, limits: VendorLimits):
        return compressed(self._ctx, opened)

    def inline_part(self, media: PreparedMedia) -> dict:
        data = base64.b64encode(media.path.read_bytes()).decode()
        return {"type": "input_audio", "input_audio": {"data": data, "format": "mp3"}}
