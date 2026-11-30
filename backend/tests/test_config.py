from pathlib import Path

import pytest

from app.core.config import Settings, safe_project_file, task_workspace


def test_key_is_masked() -> None:
    settings = Settings(base_url="https://example.test/v1", api_key="secret-value")
    assert settings.masked_key == "****alue"
    assert "secret-value" not in str(settings.masked_key)


def test_task_workspace_rejects_escape() -> None:
    with pytest.raises(ValueError):
        task_workspace("../../outside")


def test_project_file_rejects_escape(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        safe_project_file(tmp_path, "../outside.txt")
