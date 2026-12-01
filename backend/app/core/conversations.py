"""保存独立对话、项目对话及其运行事件。"""

from __future__ import annotations

import asyncio
import sqlite3
import uuid
from pathlib import Path

import aiosqlite
from pydantic import BaseModel, ConfigDict, Field

from app.core.store import now


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str | None = None


class Conversation(BaseModel):
    id: str
    project_id: str | None
    title: str
    created_at: str
    updated_at: str


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=50_000)
    model: str = Field(min_length=1, max_length=200)


class Message(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    created_at: str


class Run(BaseModel):
    id: str
    conversation_id: str
    status: str
    model: str
    created_at: str
    finished_at: str | None = None


class RunEvent(BaseModel):
    id: int
    run_id: str
    event_type: str
    message: str
    created_at: str


class ConversationStore:
    def __init__(self, database: Path, secret: str = "") -> None:
        self.database = database
        self.secret = secret

    def redact(self, content: str) -> str:
        return content.replace(self.secret, "[REDACTED]") if self.secret else content

    async def init(self) -> None:
        async with aiosqlite.connect(self.database) as db:
            await db.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    project_id TEXT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES projects(id)
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_project
                    ON conversations(project_id, updated_at);
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id)
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conversation
                    ON messages(conversation_id, created_at);
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    model TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    finished_at TEXT,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id)
                );
                CREATE TABLE IF NOT EXISTS run_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES runs(id)
                );
                CREATE INDEX IF NOT EXISTS idx_run_events_run ON run_events(run_id, id);
            """)
            await db.execute(
                "UPDATE runs SET status='interrupted', finished_at=? WHERE status='running'",
                (now(),),
            )
            await db.commit()

    async def create(self, project_id: str | None) -> Conversation:
        stamp = now()
        item = Conversation(
            id=str(uuid.uuid4()), project_id=project_id,
            title="新对话", created_at=stamp, updated_at=stamp,
        )
        async with aiosqlite.connect(self.database) as db:
            await db.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?, ?)",
                (item.id, item.project_id, item.title, stamp, stamp),
            )
            await db.commit()
        return item

    async def list(self) -> list[Conversation]:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM conversations ORDER BY updated_at DESC"
            ) as cursor:
                rows = await cursor.fetchall()
        return [Conversation(**dict(row)) for row in rows]

    async def get(self, conversation_id: str) -> Conversation | None:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM conversations WHERE id=?", (conversation_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return Conversation(**dict(row)) if row else None

    async def delete(self, conversation_id: str) -> bool:
        async with aiosqlite.connect(self.database) as db:
            await db.execute("BEGIN IMMEDIATE")
            async with db.execute(
                "SELECT 1 FROM conversations WHERE id=?", (conversation_id,)
            ) as cursor:
                if await cursor.fetchone() is None:
                    return False
            async with db.execute(
                "SELECT 1 FROM runs WHERE conversation_id=? AND status='running' LIMIT 1",
                (conversation_id,),
            ) as cursor:
                if await cursor.fetchone() is not None:
                    raise ValueError("对话仍在运行，请先停止后重试")
            await db.execute(
                "DELETE FROM run_events WHERE run_id IN "
                "(SELECT id FROM runs WHERE conversation_id=?)", (conversation_id,)
            )
            await db.execute("DELETE FROM runs WHERE conversation_id=?", (conversation_id,))
            await db.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
            await db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
            await db.commit()
        return True

    async def messages(self, conversation_id: str) -> list[Message]:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at, rowid",
                (conversation_id,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [Message(**dict(row)) for row in rows]

    async def add_message(self, conversation_id: str, role: str, content: str) -> Message:
        stamp = now()
        item = Message(
            id=str(uuid.uuid4()), conversation_id=conversation_id,
            role=role, content=self.redact(content), created_at=stamp,
        )
        async with aiosqlite.connect(self.database) as db:
            await db.execute(
                "INSERT INTO messages VALUES (?, ?, ?, ?, ?)",
                (item.id, item.conversation_id, role, item.content, stamp),
            )
            if role == "user":
                await db.execute(
                    "UPDATE conversations SET title="
                    "CASE WHEN title='新对话' THEN ? ELSE title END, "
                    "updated_at=? WHERE id=?",
                    (self.redact(content.strip().splitlines()[0])[:40], stamp, conversation_id),
                )
            else:
                await db.execute(
                    "UPDATE conversations SET updated_at=? WHERE id=?", (stamp, conversation_id)
                )
            await db.commit()
        return item

    async def create_run(self, conversation_id: str, model: str) -> Run:
        item = Run(
            id=str(uuid.uuid4()), conversation_id=conversation_id,
            status="running", model=model, created_at=now(),
        )
        async with aiosqlite.connect(self.database) as db:
            await db.execute(
                "INSERT INTO runs (id, conversation_id, status, model, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (item.id, conversation_id, item.status, model, item.created_at),
            )
            await db.commit()
        return item

    async def get_run(self, run_id: str) -> Run | None:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM runs WHERE id=?", (run_id,)) as cursor:
                row = await cursor.fetchone()
        return Run(**dict(row)) if row else None

    async def active_run(self, conversation_id: str) -> Run | None:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM runs WHERE conversation_id=? AND status='running' "
                "ORDER BY created_at DESC LIMIT 1", (conversation_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return Run(**dict(row)) if row else None

    async def latest_run(self, conversation_id: str) -> Run | None:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM runs WHERE conversation_id=? "
                "ORDER BY created_at DESC LIMIT 1", (conversation_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return Run(**dict(row)) if row else None

    async def finish_run(
        self, run_id: str, status: str, event_type: str, message: str,
    ) -> None:
        def write() -> None:
            with sqlite3.connect(self.database, timeout=30) as db:
                db.execute(
                    "UPDATE runs SET status=?, finished_at=? WHERE id=?",
                    (status, now(), run_id),
                )
                db.execute(
                    "INSERT INTO run_events (run_id, event_type, message, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (run_id, event_type, self.redact(message)[:4000], now()),
                )

        await asyncio.to_thread(write)

    async def event(self, run_id: str, event_type: str, message: str) -> None:
        def write() -> None:
            with sqlite3.connect(self.database, timeout=30) as db:
                db.execute(
                    "INSERT INTO run_events (run_id, event_type, message, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (run_id, event_type, self.redact(message)[:4000], now()),
                )

        await asyncio.to_thread(write)

    async def events_after(self, run_id: str, last_id: int) -> list[RunEvent]:
        async with aiosqlite.connect(self.database) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM run_events WHERE run_id=? AND id>? ORDER BY id",
                (run_id, last_id),
            ) as cursor:
                rows = await cursor.fetchall()
        return [RunEvent(**dict(row)) for row in rows]
