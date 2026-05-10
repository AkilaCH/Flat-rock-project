from __future__ import annotations

import csv
import io
from pathlib import Path

from docx import Document
from pypdf import PdfReader


class ExtractionError(Exception):
    pass


def extract_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()

    if suffix in {".txt", ".md"}:
        return _decode_text(content)

    if suffix == ".csv":
        return _csv_to_text(content)

    if suffix == ".pdf":
        return _pdf_to_text(content)

    if suffix == ".docx":
        return _docx_to_text(content)

    raise ExtractionError(
        f"Unsupported attachment type '{suffix or 'unknown'}'. "
        "Supported: PDF, DOCX, CSV, TXT, MD."
    )


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ExtractionError("Could not decode text attachment")

    text = text.strip()

    if len(text) < 20:
        raise ExtractionError("Attachment contains too little readable text")

    return text


def _csv_to_text(content: bytes) -> str:
    raw = _decode_text(content)
    reader = csv.reader(io.StringIO(raw))

    lines: list[str] = []

    for row in reader:
        cleaned = [cell.strip() for cell in row if cell.strip()]

        if not cleaned:
            continue

        if len(cleaned) == 2:
            lines.append(": ".join(cleaned))
        else:
            lines.append(" | ".join(cleaned))

    text = "\n".join(lines).strip()

    if len(text) < 20:
        raise ExtractionError("CSV attachment does not contain enough usable text")

    return text


def _pdf_to_text(content: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as exc:
        raise ExtractionError(f"Could not open PDF: {exc}") from exc

    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    text = "\n".join(page for page in pages if page)

    if len(text) < 20:
        raise ExtractionError(
            "PDF does not contain extractable text. OCR is not enabled in this demo."
        )

    return text


def _docx_to_text(content: bytes) -> str:
    try:
        doc = Document(io.BytesIO(content))
    except Exception as exc:
        raise ExtractionError(f"Could not open DOCX: {exc}") from exc

    text = "\n".join(
        paragraph.text
        for paragraph in doc.paragraphs
        if paragraph.text.strip()
    )

    if len(text) < 20:
        raise ExtractionError("DOCX attachment does not contain enough readable text")

    return text