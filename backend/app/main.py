"""FastAPI entry point and persistent pipeline lifespan."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.graph import Pipeline
from app.api.conversations import router as conversations_router
from app.api.projects import router as projects_router
from app.api.routes import router
from app.core.config import DATA_DIR, Settings
from app.core.conversations import ConversationStore
from app.core.store import TaskStore
from app.core.workspaces import WorkspaceStore


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings.load()
    store = TaskStore(DATA_DIR / "app.db", secret=settings.api_key)
    await store.init()
    workspaces = WorkspaceStore(store.database)
    await workspaces.init()
    app.state.workspaces = workspaces
    conversations = ConversationStore(store.database, secret=settings.api_key)
    await conversations.init()
    app.state.conversations = conversations
    app.state.conversation_locks = {}
    app.state.conversation_tasks = {}
    app.state.conversation_ready = set()
    app.state.conversation_stop_requested = set()
    async with AsyncSqliteSaver.from_conn_string(str(DATA_DIR / "checkpoints.db")) as saver:
        pipeline = Pipeline(settings, store, saver)
        app.state.runtime = SimpleNamespace(
            settings=settings, store=store, pipeline=pipeline, graph=pipeline.build(), running=set()
        )
        yield
        tasks = list(app.state.runtime.running)
        tasks.extend(app.state.conversation_tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="PRD Agent Platform", version="0.1.0", lifespan=lifespan)
app.include_router(router)
app.include_router(projects_router)
app.include_router(conversations_router)


@app.exception_handler(HTTPException)
async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
    names = {
        400: "BAD_REQUEST",
        404: "NOT_FOUND",
        409: "INVALID_STATE_TRANSITION",
        502: "UPSTREAM_ERROR",
    }
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": names.get(exc.status_code, "HTTP_ERROR"),
            "message": str(exc.detail),
            "detail": None,
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "code": "VALIDATION_ERROR",
            "message": "Request validation failed",
            "detail": None,
        },
    )


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
