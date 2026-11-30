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
    table_parts = [
        " | ".join(cell.text.strip() for cell in row.cells)
        for table in document.tables
        for row in table.rows
    ]
    table_text = "\n".join(table_parts)
    if table_text and len(converted.strip()) < len(table_text.strip()):
        return f"{converted}\n\n## Extracted tables\n{table_text}"
    return converted


async def parse_prd(path: Path) -> str:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("Unsupported PRD format")
    text = (await asyncio.to_thread(_parse_document, path)).strip()
    if not text:
        raise ValueError("PRD is empty")
    return text
