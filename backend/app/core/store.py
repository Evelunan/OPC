"""SQLite task metadata and replayable event log."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite


def now() -> str:
    return datetime.now(UTC).isoformat()


class TaskStore:
    def __init__(self, database: Path, secret: str = "") -> None:
        self.database = database
        self.secret = secret

    def redact(self, value: str) -> str:
        return value.replace(self.secret, "[REDACTED]") if self.secret else value

    async def init(self) -> None:
        self.database.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.database) as db:
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    prd_filename TEXT NOT NULL,
                    selected_model TEXT NOT NULL,
                    workspace_dir TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS task_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    message TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(task_id) REFERENCES tasks(id)
                );
                CREATE INDEX IF NOT EXISTS idx_task_events_task_id ON task_events(task_id, id);
                """
            )
            await db.commit()

    async def create(self, task: dict[str, str]) -> None:
        timestamp = now()
        async with aiosqlite.connect(self.database) as db:
            await db.execute(
                "INSERT INTO tasks "
                "(id,title,status,prd_filename,selected_model,workspace_dir,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    task["id"],
                    task["title"],
                    "queued",
                    task["prd_filename"],
                    task["selected_model"],
                    task["workspace_dir"],
                    timestamp,
                    timestamp,
                ),
            )
            await db.commit()

    async def get(self, task_id: str) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        result = dict(row)
        result["snapshot"] = json.loads(result.pop("snapshot_json"))
        return result

    async def list(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM tasks ORDER BY created_at DESC") as cursor:
                rows = await cursor.fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item.pop("snapshot_json")
            item["snapshot"] = {}
            result.append(item)
        return result

    async def transition(self, task_id: str, expected: str, target: str) -> bool:
        async with aiosqlite.connect(self.database) as db:
            cursor = await db.execute(
                "UPDATE tasks SET status=?,updated_at=? WHERE id=? AND status=?",
                (target, now(), task_id, expected),
            )
            await db.commit()
            return cursor.rowcount == 1

    async def update(self, task_id: str, status: str, snapshot: dict[str, Any]) -> None:
        async with aiosqlite.connect(self.database) as db:
            await db.execute(
                "UPDATE tasks SET status=?,snapshot_json=?,updated_at=? WHERE id=?",
                (status, json.dumps(snapshot, ensure_ascii=False), now(), task_id),
            )
            await db.commit()

    async def event(
        self,
        task_id: str,
        event_type: str,
        stage: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        async with aiosqlite.connect(self.database) as db:
            await db.execute(
                "INSERT INTO task_events "
                "(task_id,event_type,stage,message,payload_json,created_at) "
                "VALUES (?,?,?,?,?,?)",
                (
                    task_id,
                    event_type,
                    stage,
                    self.redact(message)[:4000],
                    self.redact(json.dumps(payload or {}, ensure_ascii=False)),
                    now(),
                ),
            )
            await db.commit()

    async def events_after(self, task_id: str, last_id: int) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM task_events WHERE task_id=? AND id>? ORDER BY id",
                (task_id, last_id),
            ) as cursor:
                rows = await cursor.fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            result.append(item)
        return result
