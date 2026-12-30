from __future__ import annotations


MIME_TYPE = "text/plain; charset=utf-8"
EXTENSION = "txt"


def generate(text: str) -> bytes:
    return text.encode("utf-8")
