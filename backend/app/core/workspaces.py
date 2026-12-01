"""管理本地项目目录选择、绑定与文件访问。"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
import stat
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

import aiosqlite
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import safe_project_file
from app.core.store import now

PICKER_SCRIPT = """
import sys
import tkinter as tk
from tkinter import filedialog

root = tk.Tk()
root.title("OPC 工作区")
root.geometry("320x80")
root.resizable(False, False)
root.attributes("-topmost", True)
tk.Label(root, text="请在 Windows 窗口中选择文件夹").pack(expand=True)
try:
    root.update()
    folder = filedialog.askdirectory(
        parent=root,
        title=sys.argv[1],
        mustexist=True,
    )
    sys.stdout.buffer.write(folder.encode("utf-8"))
finally:
    root.destroy()
"""


class FolderRequest(BaseModel):
    mode: str = Field(pattern=r"^(open|create)$")


class FolderSelection(BaseModel):
    selection_token: str
    path: str


class ProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    selection_token: str = Field(min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=120)


class Project(BaseModel):
    id: str
    name: str
    root_path: str
    created_at: str
    available: bool = True


class WorkspaceEntry(BaseModel):
    path: str
    name: str
    is_directory: bool


@dataclass(frozen=True)
class Directory:
    path: Path
    device: int
    inode: int

    @classmethod
    def read(cls, path: Path) -> Directory:
        root = path.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("所选位置不是目录")
        info = root.stat()
        return cls(root, info.st_dev, info.st_ino)


@dataclass(frozen=True)
class Selection:
    directory: Directory
    mode: str
    expires: float


def pick_windows_folder(mode: str) -> Path | None:
    if os.name != "nt":
        raise NotImplementedError("本地目录选择器目前支持 Windows")
    title = "选择项目的保存位置" if mode == "create" else "选择已有项目文件夹"
    result = subprocess.run(
        [sys.executable, "-c", PICKER_SCRIPT, title],
        check=True,
        capture_output=True,
        encoding="utf-8",
        timeout=180,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return Path(result.stdout) if result.stdout else None


def project_folder_name(name: str | None) -> str:
    value = (name or "").strip()
    if (
        not value
        or value.endswith(".")
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
        or PureWindowsPath(value).is_reserved()
    ):
        raise ValueError("请输入有效的 Windows 文件夹名称")
    return value


def hidden_workspace_entry(name: str) -> bool:
    normalized = name.rstrip(" .").casefold()
    return normalized in {".git", ".env"} or normalized.startswith(".env.")


def is_workspace_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def safe_workspace_entry(workspace: Path, relative_path: str) -> Path:
    if not relative_path:
        return workspace
    parts = relative_path.split("/")
    if any(
        part in {"", ".", ".."} or ":" in part or "\\" in part or hidden_workspace_entry(part)
        for part in parts
    ):
        raise ValueError("文件路径无效或不允许访问")
    target = workspace
    for part in parts:
        target = target / part
        if is_workspace_link(target.lstat()):
            raise ValueError("不允许通过链接访问项目文件")
    resolved = safe_project_file(workspace, relative_path)
    if any(hidden_workspace_entry(part) for part in resolved.relative_to(workspace).parts):
        raise ValueError("文件路径无效或不允许访问")
    return resolved


def _list_workspace_files(workspace: Path, relative_path: str) -> list[WorkspaceEntry]:
    directory = safe_workspace_entry(workspace, relative_path)
    entries: list[WorkspaceEntry] = []
    for path in directory.iterdir():
        if hidden_workspace_entry(path.name):
            continue
        try:
            info = path.lstat()
        except (FileNotFoundError, PermissionError):
            continue
        if is_workspace_link(info):
            continue
        is_directory = stat.S_ISDIR(info.st_mode)
        if is_directory or stat.S_ISREG(info.st_mode):
            entries.append(WorkspaceEntry(
                path=path.relative_to(workspace).as_posix(),
                name=path.name,
                is_directory=is_directory,
            ))
    return sorted(entries, key=lambda item: (not item.is_directory, item.name.casefold()))


def _read_workspace_file(workspace: Path, relative_path: str) -> str:
    target = safe_workspace_entry(workspace, relative_path)
    if not target.is_file():
        raise ValueError("指定路径不是文件")
    with target.open("rb") as stream:
        data = stream.read(500_001)
    if len(data) > 500_000:
        raise ValueError("文件超过预览大小限制")
    if b"\x00" in data:
        raise ValueError("该文件为二进制格式，无法预览")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("仅支持预览 UTF-8 文本文件") from exc


class WorkspaceStore:
    def __init__(self, database: Path) -> None:
        self.database = database
        self.selections: dict[str, Selection] = {}

    async def init(self) -> None:
        await asyncio.to_thread(self.database.parent.mkdir, parents=True, exist_ok=True)
        async with aiosqlite.connect(self.database) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    root_path TEXT NOT NULL,
                    device TEXT NOT NULL,
                    inode TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(device, inode)
                )
            """)
            await db.commit()

    def issue_selection(self, directory: Directory, mode: str) -> FolderSelection:
        timestamp = time.monotonic()
        self.selections = {
            token: selection for token, selection in self.selections.items()
            if selection.expires > timestamp
        }
        token = secrets.token_urlsafe(32)
        self.selections[token] = Selection(directory, mode, timestamp + 300)
        return FolderSelection(selection_token=token, path=str(directory.path))

    def consume_selection(self, token: str, name: str | None) -> Selection:
        selection = self.selections.get(token)
        if selection is None or selection.expires <= time.monotonic():
            raise ValueError("目录选择已失效，请重新选择")
        if selection.mode == "create":
            project_folder_name(name)
        return self.selections.pop(token)

    async def bind(self, selection: Selection, name: str | None) -> Project:
        selected = selection.directory
        if Directory.read(selected.path) != selected:
            raise ValueError("所选目录已更改，请重新选择")
        directory = selected
        created = None
        if selection.mode == "create":
            target = selected.path / project_folder_name(name)
            await asyncio.to_thread(target.mkdir)
            created = target
        try:
            if created is not None:
                directory = Directory.read(created)
                if directory.path.parent != selected.path:
                    raise ValueError("新目录不在所选位置内")
            project = Project(
                id=str(uuid.uuid4()),
                name=directory.path.name or str(directory.path),
                root_path=str(directory.path),
                created_at=now(),
            )
            async with aiosqlite.connect(self.database) as db:
                await db.execute(
                    """INSERT INTO projects (id, name, root_path, device, inode, created_at)
                       VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(device, inode) DO NOTHING""",
                    (project.id, project.name, project.root_path,
                     str(directory.device), str(directory.inode), project.created_at),
                )
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT * FROM projects WHERE device=? AND inode=?",
                    (str(directory.device), str(directory.inode)),
                ) as cursor:
                    row = await cursor.fetchone()
                await db.commit()
        except Exception:
            if created is not None and directory != selected:
                try:
                    if Directory.read(created) == directory:
                        created.rmdir()
                except (OSError, ValueError):
                    pass
            raise
        return self.project(row)

    async def list(self) -> list[Project]:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM projects ORDER BY created_at DESC") as cursor:
                rows = await cursor.fetchall()
        return await asyncio.to_thread(lambda: [self.project(row) for row in rows])

    async def get(self, project_id: str) -> Project | None:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM projects WHERE id=?", (project_id,)) as cursor:
                row = await cursor.fetchone()
        return await asyncio.to_thread(self.project, row) if row else None

    async def files(self, project_id: str, relative_path: str) -> list[WorkspaceEntry]:
        project = await self.require_available(project_id)
        return await asyncio.to_thread(
            _list_workspace_files, Path(project.root_path), relative_path,
        )

    async def read_file(self, project_id: str, relative_path: str) -> str:
        project = await self.require_available(project_id)
        return await asyncio.to_thread(_read_workspace_file, Path(project.root_path), relative_path)

    async def require_available(self, project_id: str) -> Project:
        project = await self.get(project_id)
        if project is None:
            raise LookupError("项目不存在")
        if not project.available:
            raise ValueError("项目目录已移动或无法访问，请重新选择")
        return project

    @staticmethod
    def project(row: aiosqlite.Row) -> Project:
        try:
            path = Path(row["root_path"])
            directory = Directory.read(path)
            available = directory == Directory(path, int(row["device"]), int(row["inode"]))
        except (OSError, ValueError):
            available = False
        return Project(**dict(row), available=available)
