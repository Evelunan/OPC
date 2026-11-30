"""Read PRDs while retaining complex DOCX table content."""

import asyncio
from pathlib import Path

from docx import Document
from markitdown import MarkItDown

SUPPORTED_SUFFIXES = {".docx", ".pdf", ".md", ".txt"}


def _parse_document(path: Path) -> str:
    if path.suffix.lower() in {".md", ".txt"}:
        return path.read_text(encoding="utf-8-sig")
    converted = MarkItDown().convert(str(path)).text_content or ""
    if path.suffix.lower() != ".docx":
        return converted
    document = Document(path)
    parts = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.extend(
                    paragraph.text.strip()
                    for paragraph in cell.paragraphs
                    if paragraph.text.strip()
                )
    structured = "\n".join(parts)
    return structured if len(structured) >= len(converted.strip()) * 0.8 else converted


async def parse_prd(path: Path) -> str:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("Unsupported PRD format")
    text = (await asyncio.to_thread(_parse_document, path)).strip()
    if not text:
        raise ValueError("PRD is empty")
    return text
