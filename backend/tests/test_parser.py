import asyncio
from pathlib import Path

import pytest

from app.agent.parser import parse_prd


@pytest.mark.asyncio
async def test_external_docx_table_is_retained() -> None:
    def find_files() -> list[Path]:
        root = Path(__file__).resolve().parents[2]
        return list((root / "sample_prds" / "acceptance").glob("*.docx"))

    files = await asyncio.to_thread(find_files)
    assert len(files) == 1
    parsed = await parse_prd(files[0])
    assert len(parsed) > 5000


@pytest.mark.asyncio
async def test_plain_text_is_supported(tmp_path: Path) -> None:
    file = tmp_path / "input.txt"
    file.write_text("Create a catalog", encoding="utf-8")
    assert await parse_prd(file) == "Create a catalog"
