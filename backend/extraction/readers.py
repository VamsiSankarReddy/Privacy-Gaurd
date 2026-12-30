from __future__ import annotations

import csv
import io


class ExtractionError(ValueError):
    """Raised when a supported document cannot be read."""


def extract_text(filename: str, content: bytes) -> str:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    try:
        if suffix == "txt":
            return content.decode("utf-8-sig")
        if suffix == "csv":
            rows = csv.reader(io.StringIO(content.decode("utf-8-sig"), newline=""))
            return "\n".join(", ".join(cell for cell in row) for row in rows)
        if suffix == "pdf":
            import fitz
            with fitz.open(stream=content, filetype="pdf") as document:
                return "\n".join(page.get_text() for page in document)
        if suffix == "docx":
            from docx import Document
            document = Document(io.BytesIO(content))
            return "\n".join(p.text for p in document.paragraphs)
    except Exception as exc:
        raise ExtractionError("The file could not be read. Check its format and contents.") from exc
    raise ExtractionError("Unsupported file type. Upload TXT, CSV, PDF, or DOCX.")
