"""验证项目对话的持久化、隔离和运行互斥。"""

import asyncio
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.conversations import router
from app.core.conversations import ConversationStore
from app.core.workspaces import Directory, WorkspaceStore


def test_conversations_persist_with_project_separation(tmp_path: Path) -> None:
    async def exercise() -> None:
        database = tmp_path / "app.db"
        workspaces = WorkspaceStore(database)
        await workspaces.init()
        projects = []
        for name in ("甲", "乙"):
            root = tmp_path / name
            root.mkdir()
            choice = workspaces.issue_selection(Directory.read(root), "open")
            projects.append(await workspaces.bind(
                workspaces.consume_selection(choice.selection_token, None), None
            ))
        store = ConversationStore(database)
        await store.init()
        first = await store.create(projects[0].id)
        second = await store.create(projects[1].id)
        independent = await store.create(None)
        await store.add_message(first.id, "user", "修改甲项目")
        await store.add_message(second.id, "user", "修改乙项目")
        await store.add_message(independent.id, "user", "讨论方案")

        restored = ConversationStore(database)
        await restored.init()
        assert {item.project_id for item in await restored.list()} == {
            projects[0].id, projects[1].id, None,
        }
        assert [item.content for item in await restored.messages(first.id)] == ["修改甲项目"]
        assert [item.content for item in await restored.messages(second.id)] == ["修改乙项目"]
        assert [item.content for item in await restored.messages(independent.id)] == ["讨论方案"]

        run = await store.create_run(first.id, "test-model")
        await store.event(run.id, "tool", "已读取工程")
        with pytest.raises(ValueError, match="仍在运行"):
            await store.delete(first.id)
        assert await store.get(first.id) is not None
        await store.finish_run(run.id, "completed", "completed", "完成")
        assert await store.delete(first.id)
        assert not await store.delete(first.id)
        assert await store.get(first.id) is None
        assert await store.messages(second.id)
        assert await store.messages(independent.id)
        with sqlite3.connect(database) as db:
            assert db.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id=?", (first.id,)
            ).fetchone()[0] == 0
            assert db.execute(
                "SELECT COUNT(*) FROM runs WHERE conversation_id=?", (first.id,)
            ).fetchone()[0] == 0
            assert db.execute(
                "SELECT COUNT(*) FROM run_events WHERE run_id=?", (run.id,)
            ).fetchone()[0] == 0
        assert (tmp_path / "甲").is_dir()

    asyncio.run(exercise())


def test_project_run_uses_authorized_root_and_blocks_concurrent_writes(
    tmp_path: Path, monkeypatch,
) -> None:
    database = tmp_path / "app.db"
    root = tmp_path / "项目"
    root.mkdir()
    workspaces = WorkspaceStore(database)
    asyncio.run(workspaces.init())
    choice = workspaces.issue_selection(Directory.read(root), "open")
    project = asyncio.run(workspaces.bind(
        workspaces.consume_selection(choice.selection_token, None), None
    ))
    store = ConversationStore(database)
    asyncio.run(store.init())
    calls: list[Path] = []
    gate = asyncio.Event()

    class FakeAdapter:
        def __init__(self, _settings) -> None:
            pass

        async def run_task(self, workspace, prompt, model, on_log, allow_bundle_fallback=True):
            calls.append(workspace)
            await on_log('{"type":"item.completed","item":{"type":"agent_message","text":"完成"}}')
            await gate.wait()
            return 0, '{"type":"item.completed","item":{"type":"agent_message","text":"完成"}}'

    async def validate(_model: str) -> None:
        return None

    from app.api import conversations

    monkeypatch.setattr(conversations, "CodexCliAdapter", FakeAdapter)
    app = FastAPI()
    app.state.workspaces = workspaces
    app.state.conversations = store
    app.state.conversation_locks = {}
    app.state.conversation_tasks = {}
    app.state.conversation_ready = set()
    app.state.conversation_stop_requested = set()
    app.state.runtime = SimpleNamespace(
        settings=SimpleNamespace(),
        pipeline=SimpleNamespace(gateway=SimpleNamespace(validate_model=validate)),
    )
    app.include_router(router)
    with TestClient(app) as client:
        first = client.post("/api/conversations", json={"project_id": project.id}).json()
        second = client.post("/api/conversations", json={"project_id": project.id}).json()
        sent = client.post(
            f"/api/conversations/{first['id']}/messages",
            json={"content": "完成需求", "model": "test-model"},
        )
        assert sent.status_code == 202
        conflict = client.post(
            f"/api/conversations/{second['id']}/messages",
            json={"content": "并发修改", "model": "test-model"},
        )
        assert conflict.status_code == 409
        assert client.delete(f"/api/conversations/{first['id']}").status_code == 409
        assert client.delete("/api/conversations/not-found").status_code == 404
        assert calls == [root.resolve()]
        run_id = sent.json()["run"]["id"]
        assert client.post(f"/api/runs/{run_id}/stop").json()["status"] == "stopped"
        for _ in range(30):
            if client.get(f"/api/runs/{run_id}").json()["status"] == "stopped":
                break
            time.sleep(0.01)
        retry = client.post(
            f"/api/conversations/{second['id']}/messages",
            json={"content": "继续修改", "model": "test-model"},
        )
        assert retry.status_code == 202
        client.post(f"/api/runs/{retry.json()['run']['id']}/stop")
        first_messages = client.get(
            f"/api/conversations/{first['id']}/messages"
        ).json()
        second_messages = client.get(
            f"/api/conversations/{second['id']}/messages"
        ).json()
        assert first_messages[0]["content"] == "完成需求"
        assert second_messages[0]["content"] == "继续修改"
        assert client.delete(f"/api/conversations/{first['id']}").json() == {
            "deleted": True,
        }
        assert client.get(f"/api/conversations/{first['id']}/messages").status_code == 404
        assert client.get(f"/api/runs/{run_id}").status_code == 404
        assert client.get(f"/api/conversations/{second['id']}/messages").status_code == 200
        assert root.is_dir()
