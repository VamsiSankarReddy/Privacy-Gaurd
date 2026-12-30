from __future__ import annotations

from dataclasses import dataclass

from backend.output import docx_writer, pdf_writer, txt_writer


@dataclass(frozen=True)
class GeneratedDocument:
    content: bytes
    media_type: str
    extension: str


WRITERS = {
    "txt": txt_writer,
    "docx": docx_writer,
    "pdf": pdf_writer,
}


class UnsupportedOutputFormat(ValueError):
    """Raised when a requested download format has no writer."""


def generate_output(text: str, output_format: str) -> GeneratedDocument:
    writer = WRITERS.get(output_format.lower())
    if writer is None:
        raise UnsupportedOutputFormat("Output format must be TXT, DOCX, or PDF.")
    return GeneratedDocument(writer.generate(text), writer.MIME_TYPE, writer.EXTENSION)
