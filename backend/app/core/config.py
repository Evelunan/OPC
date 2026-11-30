"""Server-only configuration loaded from the project root."""

from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

ROOT_DIR = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT_DIR / "backend" / "data"
PROJECTS_DIR = ROOT_DIR / "generated_projects"


@dataclass(frozen=True)
class Settings:
    base_url: str
    api_key: str

    @classmethod
    def load(cls) -> "Settings":
        values = dotenv_values(ROOT_DIR / ".env", encoding="utf-8-sig")
        return cls(
            base_url=(values.get("BASE_URL") or "").strip().rstrip("/"),
            api_key=(values.get("API_KEY") or "").strip(),
        )

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    @property
    def masked_key(self) -> str | None:
        if not self.api_key:
            return None
        return f"****{self.api_key[-4:]}"


def task_workspace(task_id: str) -> Path:
    if not task_id or any(char not in "0123456789abcdef-" for char in task_id):
        raise ValueError("Invalid task ID")
    target = (PROJECTS_DIR / task_id).resolve()
    if not target.is_relative_to(PROJECTS_DIR.resolve()):
        raise ValueError("Workspace outside generated projects")
    return target


def safe_project_file(workspace: Path, relative_path: str) -> Path:
    target = (workspace / relative_path).resolve()
    if not target.is_relative_to(workspace.resolve()):
        raise ValueError("File outside task workspace")
    return target
