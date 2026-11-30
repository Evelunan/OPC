"""Task lifecycle, approvals, events, and generated artifacts."""

import asyncio
import json
import logging
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from langgraph.types import Command
from pydantic import ValidationError
from sse_starlette.sse import EventSourceResponse

from app.agent.models import (
    AnalyzedPRD,
    ArchitectureApproval,
    ModuleSpec,
    ScopeSelection,
    StubEntitySpec,
)
from app.agent.parser import SUPPORTED_SUFFIXES
from app.agent.scope import apply_scope, validate_architecture_scope
from app.agent.state import PipelineState
from app.core.config import safe_project_file, task_workspace

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def runtime(request: Request) -> Any:
    return request.app.state.runtime


async def require_task(request: Request, task_id: str) -> dict[str, Any]:
    task = await runtime(request).store.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


async def run_pipeline(request: Request, task_id: str, initial: PipelineState | Command) -> None:
    service = runtime(request)
    try:
        result = await service.graph.ainvoke(
            initial,
            {"configurable": {"thread_id": task_id}, "recursion_limit": 30},
        )
        if "__interrupt__" in result:
            snapshot = await service.graph.aget_state({"configurable": {"thread_id": task_id}})
            task = await service.store.get(task_id)
            if task:
                await service.store.update(task_id, task["status"], dict(snapshot.values))
        elif result.get("deliverable_zip_path"):
            status = "completed" if result.get("verification_passed") else "failed"
            await service.store.update(task_id, status, result)
    except Exception as exc:
        logger.error("Pipeline failed for task %s: %s", task_id, type(exc).__name__)
        task = await service.store.get(task_id)
        await service.store.update(task_id, "failed", task["snapshot"] if task else {})
        await service.store.event(task_id, "failed", "pipeline", str(exc))


def schedule(request: Request, task_id: str, initial: PipelineState | Command) -> None:
    service = runtime(request)
    task = asyncio.create_task(run_pipeline(request, task_id, initial))
    service.running.add(task)
    task.add_done_callback(service.running.discard)


@router.get("/llm/status")
async def llm_status(request: Request) -> dict[str, str | bool | None]:
    settings = runtime(request).settings
    return {
        "configured": settings.configured,
        "base_url": settings.base_url or None,
        "api_key_masked": settings.masked_key,
    }


@router.get("/llm/models")
async def llm_models(request: Request, refresh: bool = False) -> dict[str, list[str]]:
    try:
        models = await runtime(request).pipeline.gateway.list_models(refresh)
    except Exception as exc:
        logger.warning("Model proxy unavailable: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Model proxy unavailable") from exc
    return {"models": models}


@router.get("/env")
async def environment() -> dict[str, str | None]:
    from app.agent.env_probe import probe_environment

    return await probe_environment()


@router.post("/tasks", status_code=202)
async def create_task(
    request: Request,
    selected_model: Annotated[str, Form()],
    file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
) -> dict[str, str]:
    if (file is None) == (not text):
        raise HTTPException(status_code=400, detail="Provide either a file or pasted text")
    try:
        await runtime(request).pipeline.gateway.validate_model(selected_model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Model proxy unavailable") from exc
    filename = Path(file.filename or "input.txt").name if file else "input.txt"
    if Path(filename).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=400, detail="Unsupported PRD format")
    task_id = str(uuid.uuid4())
    workspace = task_workspace(task_id)
    input_dir = workspace / "input"
    input_dir.mkdir(parents=True, exist_ok=True)
    contents = await file.read(MAX_UPLOAD_BYTES + 1) if file else (text or "").encode("utf-8")
    if not contents or len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="PRD is empty or too large")
    prd_path = safe_project_file(workspace, f"input/{filename}")
    await asyncio.to_thread(prd_path.write_bytes, contents)
    await runtime(request).store.create(
        {
            "id": task_id,
            "title": Path(filename).stem,
            "prd_filename": filename,
            "selected_model": selected_model,
            "workspace_dir": str(workspace),
        }
    )
    state: PipelineState = {
        "task_id": task_id,
        "selected_model": selected_model,
        "prd_path": str(prd_path),
        "prd_filename": filename,
        "workspace_dir": str(workspace),
        "coding_attempts": 0,
        "heal_round": 0,
        "max_heal_rounds": 2,
    }
    schedule(request, task_id, state)
    return {"task_id": task_id}


@router.get("/tasks")
async def list_tasks(request: Request) -> list[dict[str, Any]]:
    return await runtime(request).store.list()


@router.get("/tasks/{task_id}")
async def get_task(request: Request, task_id: str) -> dict[str, Any]:
    return await require_task(request, task_id)


@router.post("/tasks/{task_id}/approve-scope", status_code=202)
async def approve_scope(
    request: Request, task_id: str, selection: ScopeSelection
) -> dict[str, str]:
    task = await require_task(request, task_id)
    if task["status"] != "waiting_scope_approval":
        raise HTTPException(status_code=409, detail="Task is not waiting for scope approval")
    try:
        analyzed = AnalyzedPRD.model_validate(task["snapshot"]["analyzed"])
        apply_scope(analyzed, selection)
    except (ValueError, KeyError, ValidationError) as exc:
        raise HTTPException(status_code=400, detail="Invalid scope selection") from exc
    if not await runtime(request).store.transition(task_id, "waiting_scope_approval", "resuming"):
        raise HTTPException(status_code=409, detail="Task state changed")
    schedule(request, task_id, Command(resume=selection.model_dump()))
    return {"task_id": task_id, "status": "resuming"}


@router.post("/tasks/{task_id}/approve-architecture", status_code=202)
async def approve_architecture(
    request: Request, task_id: str, approval: ArchitectureApproval
) -> dict[str, str]:
    task = await require_task(request, task_id)
    if task["status"] != "waiting_architecture_approval":
        raise HTTPException(status_code=409, detail="Task is not waiting for architecture approval")
    try:
        validate_architecture_scope(
            approval.architecture_ir,
            [ModuleSpec.model_validate(item) for item in task["snapshot"]["approved_modules"]],
            [StubEntitySpec.model_validate(item) for item in task["snapshot"]["stub_entities"]],
        )
    except (ValueError, KeyError, ValidationError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not await runtime(request).store.transition(
        task_id, "waiting_architecture_approval", "resuming"
    ):
        raise HTTPException(status_code=409, detail="Task state changed")
    schedule(request, task_id, Command(resume=approval.model_dump()))
    return {"task_id": task_id, "status": "resuming"}


@router.get("/tasks/{task_id}/events")
async def task_events(
    request: Request, task_id: str, after: int = Query(0, ge=0)
) -> EventSourceResponse:
    await require_task(request, task_id)

    async def generate():
        last = after
        while True:
            if await request.is_disconnected():
                break
            items = await runtime(request).store.events_after(task_id, last)
            for item in items:
                last = item["id"]
                yield {
                    "id": str(last),
                    "event": item["event_type"],
                    "data": json.dumps(item, ensure_ascii=False),
                }
            await asyncio.sleep(0.5)

    return EventSourceResponse(generate(), ping=15)


@router.get("/tasks/{task_id}/files")
async def list_files(request: Request, task_id: str) -> dict[str, list[dict[str, Any]]]:
    await require_task(request, task_id)
    workspace = task_workspace(task_id)
    files = await asyncio.to_thread(
        lambda: [
            {
                "path": str(file.relative_to(workspace)).replace("\\", "/"),
                "size": file.stat().st_size,
            }
            for file in workspace.rglob("*")
            if file.is_file()
            and not file.is_symlink()
            and file.stat().st_size < 100_000_000
            and not set(file.relative_to(workspace).parts).intersection(
                {"node_modules", ".venv", ".git"}
            )
        ]
    )
    return {"files": files}


@router.get("/tasks/{task_id}/files/content")
async def file_content(request: Request, task_id: str, path: str) -> dict[str, str | bool]:
    await require_task(request, task_id)
    workspace = task_workspace(task_id)
    try:
        target = safe_project_file(workspace, path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid file path") from exc
    if not target.is_file() or target.is_symlink():
        raise HTTPException(status_code=404, detail="File not found")
    if target.stat().st_size > 500_000:
        raise HTTPException(status_code=413, detail="File too large to preview")
    try:
        return {
            "content": await asyncio.to_thread(target.read_text, encoding="utf-8"),
            "truncated": False,
        }
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=415, detail="Binary file cannot be previewed") from exc


@router.get("/tasks/{task_id}/download")
async def download(request: Request, task_id: str) -> FileResponse:
    task = await require_task(request, task_id)
    archive = task["snapshot"].get("deliverable_zip_path")
    if not archive:
        raise HTTPException(status_code=404, detail="Deliverable not ready")
    target = safe_project_file(task_workspace(task_id), Path(archive).name)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Deliverable not found")
    return FileResponse(target, filename=target.name, media_type="application/zip")
