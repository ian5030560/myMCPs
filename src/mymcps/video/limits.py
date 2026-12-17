"""What each vendor accepts in one request. The one place to edit when a vendor changes.

Sizes are decimal megabytes (the smaller reading of "MB"), so a file near the limit is not sent
on a technicality. A vendor that is not listed, or a limit that is not set, is unknown: nothing
is refused for it and the vendor's own error is passed on.
"""

from __future__ import annotations

from mymcps.core.questions import MediaLimits

MB = 1_000_000


# Gemini: 20 MB is the size Google advises for inline data (the hard limit is 100 MB for a whole
# request) and the Files API takes 2 GB per file. These come from the vendor's documentation; the
# manual checklist confirms them against the real service.
#
# There is no ``max_seconds`` for Gemini on purpose: how many hours fit in one request depends on
# the model (tokens per second of video differ between generations) and on what is in the video,
# so any number is wrong for some model. In a real run 2.9 hours was refused and 2.81 accepted
# (video-manual-findings 02). The provider says when a video is too long and the watcher adds the
# way forward to its words.
LIMITS: dict[str, MediaLimits] = {
    "gemini": MediaLimits(inline_bytes=20 * MB, files_api=True, max_bytes=2_000 * MB),
}


def limits_for(vendor: str) -> MediaLimits:
    return LIMITS.get(vendor, MediaLimits())
