"""提供项目对话、独立对话和可重放的运行事件。"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from app.agent.coding_adapter import CodexCliAdapter
from app.core.conversations import (
    Conversation,
    ConversationCreate,
    ConversationStore,
    Message,
    MessageCreate,
    Run,
    RunEvent,
)
from app.core.workspaces import WorkspaceStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


class SendResult(BaseModel):
    message: Message
    run: Run


def service(request: Request) -> ConversationStore:
    return request.app.state.conversations


async def require_conversation(request: Request, conversation_id: str) -> Conversation:
    conversation = await service(request).get(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="对话不存在")
    return conversation


@router.post("/conversations", status_code=201)
async def create_conversation(request: Request, body: ConversationCreate) -> Conversation:
    if body.project_id is not None:
        workspaces: WorkspaceStore = request.app.state.workspaces
        try:
            await workspaces.require_available(body.project_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await service(request).create(body.project_id)


@router.get("/conversations")
async def list_conversations(request: Request) -> list[Conversation]:
    return await service(request).list()


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(request: Request, conversation_id: str) -> dict[str, bool]:
    conversation = await require_conversation(request, conversation_id)
    lock_key = conversation.project_id or conversation.id
    locks: dict[str, asyncio.Lock] = request.app.state.conversation_locks
    lock = locks.setdefault(lock_key, asyncio.Lock())
    if lock.locked():
        raise HTTPException(status_code=409, detail="该项目或对话仍在运行，请先停止后重试")
    await lock.acquire()
    try:
        try:
            deleted = await service(request).delete(conversation_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail="对话不存在")
    finally:
        lock.release()
    return {"deleted": True}


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(request: Request, conversation_id: str) -> list[Message]:
    await require_conversation(request, conversation_id)
    return await service(request).messages(conversation_id)


@router.get("/conversations/{conversation_id}/active-run")
async def active_run(request: Request, conversation_id: str) -> Run | None:
    await require_conversation(request, conversation_id)
    return await service(request).active_run(conversation_id)


@router.get("/conversations/{conversation_id}/latest-run")
async def latest_run(request: Request, conversation_id: str) -> Run | None:
    await require_conversation(request, conversation_id)
    return await service(request).latest_run(conversation_id)


def _last_agent_message(output: str) -> str:
    for line in reversed(output.splitlines()):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                return item["text"]
    return "执行已结束，请查看运行记录和项目文件。"


async def _run(request: Request, conversation: Conversation, run: Run, lock: asyncio.Lock) -> None:
    store = service(request)
    try:
        history = await store.messages(conversation.id)
        if conversation.project_id:
            workspaces: WorkspaceStore = request.app.state.workspaces
            project = await workspaces.require_available(conversation.project_id)
            adapter = CodexCliAdapter(request.app.state.runtime.settings)
            context = "\n".join(
                f"{item.role}: {item.content}" for item in history[-12:]
            )
            prompt = (
                "你是软件开发 Agent。请在当前项目中完成用户的最新请求；先检查现有代码和 Git 状态，"
                "保留已有改动，按需修改并验证。只在需要时讨论方案，不要强制 PRD 或固定确认关卡。"
                "不要输出密钥。\n\n当前对话：\n" + context
            )

            async def on_log(line: str) -> None:
                try:
                    event = json.loads(line)
                    event_type = event.get("type")
                    if event_type == "item.completed":
                        item = event.get("item", {})
                        kind = item.get("type", "工具")
                        if kind == "agent_message":
                            value = item.get("text", "")
                            if value:
                                await store.event(run.id, "agent", value)
                        else:
                            value = item.get("command") or item.get("text") or kind
                            await store.event(run.id, "tool", str(value)[:1000])
                    elif event_type == "turn.failed":
                        await store.event(run.id, "error", "编码执行失败")
                except (json.JSONDecodeError, AttributeError):
                    await store.event(run.id, "log", line[:1000])

            request.app.state.conversation_ready.add(run.id)
            if run.id in request.app.state.conversation_stop_requested:
                raise asyncio.CancelledError
            code, output = await adapter.run_task(
                Path(project.root_path), prompt, run.model, on_log,
                allow_bundle_fallback=False,
            )
            if code != 0:
                raise RuntimeError("编码执行未完成，请查看运行记录")
            reply = _last_agent_message(output)
        else:
            request.app.state.conversation_ready.add(run.id)
            if run.id in request.app.state.conversation_stop_requested:
                raise asyncio.CancelledError
            async with request.app.state.runtime.pipeline.gateway.client() as client:
                response = await client.responses.create(
                    model=run.model,
                    instructions="你是软件开发助手。根据当前对话回答；没有项目目录时不要声称已修改文件。",
                    input=[
                        {"role": item.role, "content": item.content}
                        for item in history[-20:]
                    ],
                )
            reply = response.output_text or "模型未返回文本。"
        await store.add_message(conversation.id, "assistant", reply)
        await store.finish_run(run.id, "completed", "completed", "执行完成")
    except asyncio.CancelledError:
        await store.finish_run(run.id, "stopped", "stopped", "用户已停止执行")
    except Exception as exc:
        logger.error("Conversation run %s failed: %s", run.id, type(exc).__name__)
        await store.finish_run(
            run.id, "failed", "failed", "执行失败，请检查模型连接或运行记录"
        )
    finally:
        lock.release()
        request.app.state.conversation_tasks.pop(run.id, None)
        request.app.state.conversation_ready.discard(run.id)
        request.app.state.conversation_stop_requested.discard(run.id)


@router.post("/conversations/{conversation_id}/messages", status_code=202)
async def send_message(
    request: Request, conversation_id: str, body: MessageCreate,
) -> SendResult:
    conversation = await require_conversation(request, conversation_id)
    if conversation.project_id:
        try:
            await request.app.state.workspaces.require_available(conversation.project_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        await request.app.state.runtime.pipeline.gateway.validate_model(body.model)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="模型代理不可用") from exc
    lock_key = conversation.project_id or conversation.id
    locks: dict[str, asyncio.Lock] = request.app.state.conversation_locks
    lock = locks.setdefault(lock_key, asyncio.Lock())
    if lock.locked():
        raise HTTPException(status_code=409, detail="该项目或对话已有运行，请等待或停止后重试")
    await lock.acquire()
    try:
        if await service(request).get(conversation_id) is None:
            raise HTTPException(status_code=404, detail="对话不存在")
        message = await service(request).add_message(conversation_id, "user", body.content)
        run = await service(request).create_run(conversation_id, body.model)
        task = asyncio.create_task(_run(request, conversation, run, lock))
        request.app.state.conversation_tasks[run.id] = task
    except Exception:
        lock.release()
        raise
    return SendResult(message=message, run=run)


@router.get("/runs/{run_id}")
async def get_run(request: Request, run_id: str) -> Run:
    run = await service(request).get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="运行不存在")
    return run


@router.get("/runs/{run_id}/events")
async def run_events(request: Request, run_id: str, after: int = 0) -> EventSourceResponse:
    if await service(request).get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="运行不存在")

    async def stream():
        last = max(after, 0)
        while True:
            events = await service(request).events_after(run_id, last)
            for event in events:
                last = event.id
                yield {"id": str(event.id), "event": event.event_type,
                       "data": event.model_dump_json()}
            current = await service(request).get_run(run_id)
            if current is None or current.status != "running":
                break
            await asyncio.sleep(0.4)

    return EventSourceResponse(stream())


@router.get("/runs/{run_id}/events/history")
async def run_event_history(request: Request, run_id: str) -> list[RunEvent]:
    if await service(request).get_run(run_id) is None:
        raise HTTPException(status_code=404, detail="运行不存在")
    return await service(request).events_after(run_id, 0)


@router.post("/runs/{run_id}/stop")
async def stop_run(request: Request, run_id: str) -> Run:
    run = await service(request).get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="运行不存在")
    task = request.app.state.conversation_tasks.get(run_id)
    if task is not None:
        request.app.state.conversation_stop_requested.add(run_id)
        if run_id in request.app.state.conversation_ready:
            task.cancel()
        await task
    return await service(request).get_run(run_id)
