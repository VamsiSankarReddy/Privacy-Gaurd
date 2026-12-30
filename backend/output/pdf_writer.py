from __future__ import annotations

from pathlib import Path

import fitz


MIME_TYPE = "application/pdf"
EXTENSION = "pdf"
PAGE_WIDTH, PAGE_HEIGHT = fitz.paper_size("a4")
MARGIN = 48
FONT_SIZE = 10.5
LINE_HEIGHT = 15


def _font_path() -> str | None:
    candidates = (
        Path("C:/Windows/Fonts/bahnschrift.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/Library/Fonts/Arial.ttf"),
    )
    return next((str(path) for path in candidates if path.is_file()), None)


def _wrap_line(line: str, font: fitz.Font, width: float) -> list[str]:
    if not line:
        return [""]
    output: list[str] = []
    remaining = line
    while remaining and font.text_length(remaining, fontsize=FONT_SIZE) > width:
        low, high = 1, len(remaining)
        while low < high:
            middle = (low + high + 1) // 2
            if font.text_length(remaining[:middle], fontsize=FONT_SIZE) <= width:
                low = middle
            else:
                high = middle - 1
        split_at = remaining.rfind(" ", 0, low + 1)
        if split_at <= 0:
            split_at = low
        output.append(remaining[:split_at])
        remaining = remaining[split_at:]
    if remaining:
        output.append(remaining)
    return output


def generate(text: str) -> bytes:
    font_path = _font_path()
    font = fitz.Font(fontfile=font_path) if font_path else fitz.Font("helv")
    document = fitz.open()
    page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    if font_path:
        page.insert_font(fontname="PGText", fontfile=font_path)
        font_name = "PGText"
    else:
        font_name = "helv"
    x = MARGIN
    width = PAGE_WIDTH - 2 * MARGIN
    y = MARGIN + FONT_SIZE
    normalized_text = text.replace("\r\n", "\n").replace("\r", "\n")
    for source_line in normalized_text.split("\n"):
        for line in _wrap_line(source_line, font, width):
            if y + LINE_HEIGHT > PAGE_HEIGHT - MARGIN:
                page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
                if font_path:
                    page.insert_font(fontname="PGText", fontfile=font_path)
                y = MARGIN + FONT_SIZE
            if line:
                page.insert_text((x, y), line, fontname=font_name, fontsize=FONT_SIZE)
            y += LINE_HEIGHT
    output = document.tobytes(garbage=4, deflate=True)
    document.close()
    return output
