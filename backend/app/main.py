"""FastAPI entry point and persistent pipeline lifespan."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

from fastapi import FastAPI
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from app.agent.graph import Pipeline
from app.api.routes import router
from app.core.config import DATA_DIR, Settings
from app.core.store import TaskStore


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.load()
    store = TaskStore(DATA_DIR / "app.db", secret=settings.api_key)
    await store.init()
    async with AsyncSqliteSaver.from_conn_string(str(DATA_DIR / "checkpoints.db")) as saver:
        pipeline = Pipeline(settings, store, saver)
        app.state.runtime = SimpleNamespace(
            settings=settings, store=store, pipeline=pipeline, graph=pipeline.build(), running=set()
        )
        yield
        tasks = list(app.state.runtime.running)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="PRD Agent Platform", version="0.1.0", lifespan=lifespan)
app.include_router(router)


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
