"""FastAPI entry point."""

from fastapi import FastAPI, HTTPException
from openai import APIError

from app.core.config import Settings
from app.llm.gateway import LLMGateway

app = FastAPI(title="PRD Agent Platform", version="0.1.0")
gateway = LLMGateway(Settings.load())


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/llm/status")
async def llm_status() -> dict[str, str | bool | None]:
    settings = gateway.settings
    return {
        "configured": settings.configured,
        "base_url": settings.base_url or None,
        "api_key_masked": settings.masked_key,
    }


@app.get("/api/llm/models")
async def llm_models(refresh: bool = False) -> dict[str, list[str]]:
    try:
        return {"models": await gateway.list_models(refresh=refresh)}
    except (ValueError, APIError, ConnectionError) as exc:
        raise HTTPException(status_code=502, detail="Model proxy unavailable") from exc
