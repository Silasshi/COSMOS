"""The grid laid over an original image, so that a model can name places in it ("B3") and a
question can be asked of one cell."""

from __future__ import annotations

import re
from pathlib import Path

GRID_LONG = 8                # grid cells along the image's longer side


def grid_shape(w: int, h: int) -> tuple[int, int]:
    if w >= h:
        return GRID_LONG, max(1, round(GRID_LONG * h / w))
    return max(1, round(GRID_LONG * w / h)), GRID_LONG


def cell_name(c: int, r: int) -> str:
    return f"{chr(65 + c)}{r + 1}"


def all_cells(cols: int, rows: int) -> list[str]:
    return [cell_name(c, r) for r in range(rows) for c in range(cols)]


def parse_cell(cell: str, cols: int, rows: int) -> tuple[int, int] | None:
    m = re.fullmatch(r"([A-Za-z])(\d{1,2})", (cell or "").strip())
    if not m:
        return None
    c, r = ord(m.group(1).upper()) - 65, int(m.group(2)) - 1
    return (c, r) if 0 <= c < cols and 0 <= r < rows else None


def grid_text(cols: int, rows: int) -> str:
    return f"{cols} columns lettered A to {chr(64 + cols)} from the left, {rows} rows numbered 1 to {rows} from the top"


def draw_grid(src: Path, dst: Path) -> tuple[int, int]:
    """The image with a labelled grid; the plain image is always sent alongside it."""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.open(src).convert("RGB")
    w, h = im.size
    cols, rows = grid_shape(w, h)
    g = ImageDraw.Draw(im)
    lw = max(1, round(min(w, h) / 500))
    for c in range(1, cols):
        x = round(c * w / cols)
        g.line([(x, 0), (x, h)], fill=(0, 0, 0), width=lw + 2)
        g.line([(x, 0), (x, h)], fill=(255, 255, 255), width=lw)
    for r in range(1, rows):
        y = round(r * h / rows)
        g.line([(0, y), (w, y)], fill=(0, 0, 0), width=lw + 2)
        g.line([(0, y), (w, y)], fill=(255, 255, 255), width=lw)
    size = max(14, round(min(w / cols, h / rows) / 6))
    try:
        font = ImageFont.load_default(size=size)
    except TypeError:
        font = ImageFont.load_default()
    for r in range(rows):
        for c in range(cols):
            x0, y0 = round(c * w / cols) + lw + 2, round(r * h / rows) + lw + 2
            label = cell_name(c, r)
            box = g.textbbox((x0, y0), label, font=font)
            g.rectangle([box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2], fill=(0, 0, 0))
            g.text((x0, y0), label, fill=(255, 255, 255), font=font)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, quality=90)
    return cols, rows


def crop_cell(src: Path, cell: str, cols: int, rows: int, dst: Path, margin: float = 0.35, min_long: int = 768) -> None:
    """One cell enlarged, with a margin of its neighbours for context and the cell outlined."""
    from PIL import Image, ImageDraw

    im = Image.open(src).convert("RGB")
    w, h = im.size
    c, r = parse_cell(cell, cols, rows)
    cw, ch = w / cols, h / rows
    x0, y0 = max(0, round((c - margin) * cw)), max(0, round((r - margin) * ch))
    x1, y1 = min(w, round((c + 1 + margin) * cw)), min(h, round((r + 1 + margin) * ch))
    crop = im.crop((x0, y0, x1, y1))
    scale = max(1.0, min_long / max(crop.size))
    if scale > 1:
        crop = crop.resize((round(crop.size[0] * scale), round(crop.size[1] * scale)), Image.LANCZOS)
    g = ImageDraw.Draw(crop)
    ox, oy = (round(c * cw) - x0) * scale, (round(r * ch) - y0) * scale
    g.rectangle([ox, oy, ox + cw * scale, oy + ch * scale], outline=(255, 255, 0), width=max(2, round(3 * scale)))
    dst.parent.mkdir(parents=True, exist_ok=True)
    crop.save(dst, quality=90)
