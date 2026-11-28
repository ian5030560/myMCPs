"""Contact sheets: many frames in one image, each cell labelled with its time.

A sheet is a way to look at many moments while attaching few images.
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

COLUMNS = 4
PER_SHEET = COLUMNS * COLUMNS
CELL_SIDE = 384         # the longest side of a cell, so a full sheet is at most 1536 px wide


def grid_shape(cells: int, columns: int = COLUMNS) -> tuple[int, int]:
    """(columns, rows) of a sheet holding ``cells`` cells; the last sheet has fewer rows."""
    wide = min(cells, columns)
    return wide, -(-cells // wide)


def sheets_of(total: int, per_sheet: int = PER_SHEET) -> list[tuple[int, int]]:
    """Which frames go on which sheet, as (first, one past the last) indexes."""
    return [(first, min(first + per_sheet, total)) for first in range(0, total, per_sheet)]


def build_sheet(frames: list[Image.Image], labels: list[str],
                cell_side: int = CELL_SIDE) -> Image.Image:
    """The frames laid out row by row, each with its label in a dark box at its top left."""
    first = frames[0].copy()
    first.thumbnail((cell_side, cell_side))
    cell_w, cell_h = first.size
    columns, rows = grid_shape(len(frames))
    sheet = Image.new("RGB", (columns * cell_w, rows * cell_h), "black")
    font = ImageFont.load_default(size=max(12, cell_h // 10))
    draw = ImageDraw.Draw(sheet)
    for index, (frame, label) in enumerate(zip(frames, labels, strict=True)):
        x, y = index % columns * cell_w, index // columns * cell_h
        sheet.paste(frame.convert("RGB").resize((cell_w, cell_h)), (x, y))
        left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
        draw.rectangle((x, y, x + right - left + 8, y + bottom - top + 6), fill="black")
        draw.text((x + 4, y + 3 - top), label, fill="white", font=font)
    return sheet
