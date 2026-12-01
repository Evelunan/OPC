"""提供本地项目目录选择和文件浏览接口。"""

import asyncio
import subprocess

from fastapi import APIRouter, HTTPException, Request

from app.core.workspaces import (
    Directory,
    FolderRequest,
    FolderSelection,
    Project,
    ProjectRequest,
    WorkspaceEntry,
    WorkspaceStore,
    pick_windows_folder,
)

router = APIRouter(prefix="/api/projects")


@router.post("/select-folder")
async def select_folder(request: Request, body: FolderRequest) -> FolderSelection | None:
    store: WorkspaceStore = request.app.state.workspaces
    try:
        path = await asyncio.to_thread(pick_windows_folder, body.mode)
        if path is None:
            return None
        directory = await asyncio.to_thread(Directory.read, path)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=408, detail="目录选择已超时") from exc
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=500, detail="无法打开 Windows 文件夹选择器") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="无法选择该目录") from exc
    return store.issue_selection(directory, body.mode)


@router.post("", status_code=201)
async def bind_project(request: Request, body: ProjectRequest) -> Project:
    store: WorkspaceStore = request.app.state.workspaces
    try:
        selection = store.consume_selection(body.selection_token, body.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        return await store.bind(selection, body.name)
    except FileExistsError as exc:
        store.selections[body.selection_token] = selection
        raise HTTPException(status_code=409, detail="同名文件或目录已存在") from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail="无法访问或创建项目目录") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("")
async def list_projects(request: Request) -> list[Project]:
    store: WorkspaceStore = request.app.state.workspaces
    return await store.list()


@router.get("/{project_id}/files")
async def list_project_files(
    request: Request, project_id: str, path: str = "",
) -> list[WorkspaceEntry]:
    store: WorkspaceStore = request.app.state.workspaces
    try:
        return await store.files(project_id, path)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail="无法读取项目目录") from exc


@router.get("/{project_id}/files/content")
async def project_file_content(request: Request, project_id: str, path: str) -> dict[str, str]:
    store: WorkspaceStore = request.app.state.workspaces
    try:
        content = await store.read_file(project_id, path)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=400, detail="无法读取项目文件") from exc
    return {"content": content}
