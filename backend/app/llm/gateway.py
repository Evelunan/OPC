"""OpenAI-compatible proxy access."""

import httpx
from openai import AsyncOpenAI

from app.core.config import Settings


class LLMGateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._models: list[str] | None = None

    def client(self) -> AsyncOpenAI:
        if not self.settings.configured:
            raise ValueError("LLM proxy is not configured")
        return AsyncOpenAI(
            base_url=self.settings.base_url,
            api_key=self.settings.api_key,
            timeout=180,
            max_retries=1,
        )

    async def list_models(self, refresh: bool = False) -> list[str]:
        if self._models is not None and not refresh:
            return self._models
        async with self.client() as client:
            result = await client.models.list()
        self._models = sorted({model.id for model in result.data})
        return self._models

    async def validate_model(self, model: str) -> None:
        if model not in await self.list_models():
            raise ValueError("Selected model is not available")

    async def probe_base_url(self) -> str:
        """Try configured URL and its /v1 form without exposing credentials."""
        base = self.settings.base_url
        if not self.settings.configured:
            raise ValueError("LLM proxy is not configured")
        candidates = [base] if base.endswith("/v1") else [base, f"{base}/v1"]
        async with httpx.AsyncClient(timeout=10) as client:
            for candidate in candidates:
                try:
                    response = await client.get(
                        f"{candidate}/models",
                        headers={"Authorization": f"Bearer {self.settings.api_key}"},
                    )
                    if response.is_success:
                        return candidate
                except httpx.HTTPError:
                    continue
        raise ConnectionError("Cannot reach the configured model proxy")
