"""Non-interactive coding agent adapter."""

import os
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.agent.process import run_command
from app.core.config import ROOT_DIR, Settings


class CodexCliAdapter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def run_task(
        self,
        workspace: Path,
        prompt: str,
        model: str,
        on_log: Callable[[str], Awaitable[None]],
    ) -> tuple[int, str]:
        env = os.environ.copy()
        env["OPENAI_API_KEY"] = self.settings.api_key
        env["OPENAI_BASE_URL"] = self.settings.base_url
        bundled = (
            ROOT_DIR
            / "backend"
            / "cli"
            / "node_modules"
            / ".bin"
            / ("codex.cmd" if os.name == "nt" else "codex")
        )
        executable = str(bundled) if bundled.exists() else "codex"
        return await run_command(
            [
                executable,
                "exec",
                "--ignore-user-config",
                "-c",
                "model_provider=proxy",
                "-c",
                "model_providers.proxy.name=Proxy",
                "-c",
                f"model_providers.proxy.base_url={self.settings.base_url}",
                "-c",
                "model_providers.proxy.env_key=OPENAI_API_KEY",
                "-c",
                "model_providers.proxy.wire_api=responses",
                "--skip-git-repo-check",
                "--sandbox",
                "workspace-write",
                "--json",
                "--ephemeral",
                "-C",
                str(workspace),
                "-m",
                model,
                "-",
            ],
            workspace,
            timeout_seconds=600,
            env=env,
            stdin=prompt,
            on_log=on_log,
        )
