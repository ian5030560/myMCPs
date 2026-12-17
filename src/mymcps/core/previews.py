"""Small JPEG previews the agent can look at, for the servers that return images.

Only the image and video servers import this module, so only they need pillow.
"""

from __future__ import annotations

import io
from pathlib import Path

from mcp.server.mcpserver import Image
from PIL import Image as PILImage


def thumbnail(source: Path | bytes, max_side: int = 512) -> Image:
    """JPEG thumbnail the agent can actually look at."""
    raw = source if isinstance(source, bytes) else Path(source).read_bytes()
    with PILImage.open(io.BytesIO(raw)) as img:
        img = img.convert("RGB")
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
    return Image(data=buf.getvalue(), format="jpeg")


def image_result(paths: list[Path], max_side: int = 512) -> list:
    """Text listing the saved paths, followed by one thumbnail per image."""
    text = "Saved:\n" + "\n".join(str(p) for p in paths)
    return [text, *(thumbnail(p, max_side) for p in paths)]
