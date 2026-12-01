import asyncio
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import projects
from app.core.workspaces import Directory, WorkspaceStore, project_folder_name


@pytest.mark.asyncio
async def test_selected_folder_is_bound_and_restored(tmp_path: Path) -> None:
    database = tmp_path / "platform" / "app.db"
    chosen = tmp_path / "existing"
    chosen.mkdir()
    store = WorkspaceStore(database)
    await store.init()
    selection = store.issue_selection(Directory.read(chosen), "open")
    project = await store.bind(store.consume_selection(selection.selection_token, None), None)

    restored = await store.list()
    assert restored == [project]
    assert project.root_path == str(chosen.resolve())
    assert project.available


@pytest.mark.asyncio
async def test_create_project_under_selected_parent(tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    store = WorkspaceStore(tmp_path / "platform.db")
    await store.init()
    selection = store.issue_selection(Directory.read(parent), "create")
    authorized = store.consume_selection(selection.selection_token, "New App")
    project = await store.bind(authorized, "New App")

    assert Path(project.root_path) == parent / "New App"


def test_selection_token_is_single_use_and_expires(tmp_path: Path) -> None:
    store = WorkspaceStore(tmp_path / "platform.db")
    selection = store.issue_selection(Directory.read(tmp_path), "open")
    store.consume_selection(selection.selection_token, None)
    with pytest.raises(ValueError, match="失效"):
        store.consume_selection(selection.selection_token, None)


@pytest.mark.parametrize("name", ["", ".", "..", "CON", "bad/name"])
def test_project_folder_name_rejects_invalid_values(name: str) -> None:
    with pytest.raises(ValueError):
        project_folder_name(name)


@pytest.mark.asyncio
async def test_picker_binds_selected_path_only_after_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    parent = tmp_path / "工作目录"
    parent.mkdir()
    (parent / "existing").mkdir()
    store = WorkspaceStore(tmp_path / "app.db")
    await store.init()
    app = FastAPI()
    app.state.workspaces = store
    app.include_router(projects.router)
    monkeypatch.setattr(projects, "pick_windows_folder", lambda mode: parent)

    with TestClient(app) as client:
        selected = client.post("/api/projects/select-folder", json={"mode": "create"})
        assert selected.status_code == 200
        assert selected.json()["path"] == str(parent)
        assert client.get("/api/projects").json() == []
        payload = {"selection_token": selected.json()["selection_token"], "name": "existing"}
        assert client.post("/api/projects", json=payload).status_code == 409
        payload["name"] = "新项目"
        bound = client.post("/api/projects", json=payload)
        assert bound.status_code == 201
        assert bound.json()["root_path"] == str(parent / "新项目")
        assert client.get("/api/projects").json() == [bound.json()]
        assert client.post("/api/projects", json=payload).status_code == 400

        monkeypatch.setattr(projects, "pick_windows_folder", lambda mode: None)
        cancelled = client.post("/api/projects/select-folder", json={"mode": "open"})
        assert cancelled.status_code == 200
        assert cancelled.json() is None


def test_browse_nested_chinese_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "agent platform" / "测试工作目录"
    nested = root / "测试目录"
    (nested / "空目录").mkdir(parents=True)
    (nested / "说明.txt").write_text("工作区内容", encoding="utf-8-sig")
    (root.parent / "其他文件.txt").touch()
    (root / ".env").touch()
    app = FastAPI()
    store = WorkspaceStore(tmp_path / "app.db")
    app.state.workspaces = store
    app.include_router(projects.router)
    monkeypatch.setattr(projects, "pick_windows_folder", lambda mode: root)

    asyncio.run(store.init())
    with TestClient(app) as client:
        selection = client.post("/api/projects/select-folder", json={"mode": "open"}).json()
        bound = client.post("/api/projects", json={"selection_token": selection["selection_token"]})
        assert bound.status_code == 201
        url = f"/api/projects/{bound.json()['id']}/files"
        assert client.get(url).json() == [
            {"name": "测试目录", "path": "测试目录", "is_directory": True},
        ]
        assert client.get(url, params={"path": "测试目录"}).json() == [
            {"name": "空目录", "path": "测试目录/空目录", "is_directory": True},
            {"name": "说明.txt", "path": "测试目录/说明.txt", "is_directory": False},
        ]
        assert client.get(url, params={"path": "测试目录/空目录"}).json() == []
        assert client.get(f"{url}/content", params={"path": "测试目录/说明.txt"}).json() == {
            "content": "工作区内容",
        }
        for path in ("../其他文件.txt", str(root.parent / "其他文件.txt"), ".env"):
            assert client.get(f"{url}/content", params={"path": path}).status_code == 400
