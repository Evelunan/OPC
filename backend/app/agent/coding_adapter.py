"""Non-interactive coding agent adapter."""

import json
import os
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.agent.process import run_command
from app.core.config import ROOT_DIR, Settings, safe_project_file


class CodexCliAdapter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def run_task(
        self,
        workspace: Path,
        prompt: str,
        model: str,
        on_log: Callable[[str], Awaitable[None]],
        allow_bundle_fallback: bool = True,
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
        code, output = await run_command(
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
        if not allow_bundle_fallback or not self._write_blocked(output):
            return code, output

        # Some hosted Codex runtimes force a read-only sandbox even when the
        # caller has authorized the task workspace. In that case ask the agent
        # for a bounded JSON file bundle and let this process write only paths
        # validated against the task workspace.
        bundle_prompt = (
            prompt
            + "\n\nThe execution runtime is read-only. Do not call tools or edit files. "
            "Return the generated or repaired files as one JSON object only, with this shape: "
            '{"files":[{"path":"relative/path","content":"utf-8 text"}]}. '
            "For new projects, include every required source, configuration, README, start script, "
            "and implementation map file. For repairs, include only changed files. "
            "Do not use markdown fences or omit files."
        )
        readonly_args = [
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
            "read-only",
            "--json",
            "--ephemeral",
            "-C",
            str(workspace),
            "-m",
            model,
            "-",
        ]
        readonly_code, readonly_output = await run_command(
            readonly_args,
            workspace,
            timeout_seconds=900,
            env=env,
            stdin=bundle_prompt,
            max_output_chars=2_000_000,
        )
        if readonly_code == 0:
            files = self._extract_bundle(readonly_output)
            if files:
                targets: list[tuple[Path, str]] = []
                for relative, content in files.items():
                    target = safe_project_file(workspace, relative)
                    if target == workspace or not relative.strip():
                        raise ValueError("Invalid generated file path")
                    targets.append((target, content))
                for target, content in targets:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8")
                await on_log(f"Wrote {len(targets)} files via validated bundle fallback")
                return 0, f"Wrote {len(targets)} files via validated bundle fallback."
        return readonly_code or code, output + "\n" + readonly_output[-2000:]

    @staticmethod
    def _write_blocked(output: str) -> bool:
        lowered = output.casefold()
        return any(
            marker in lowered
            for marker in (
                "read-only sandbox",
                "workspace runtime is unavailable",
                "blocked by policy",
                "rejected by user approval settings",
            )
        )

    @staticmethod
    def _extract_bundle(output: str) -> dict[str, str]:
        candidates: list[str] = []
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "item.completed":
                item = event.get("item", {})
                if item.get("type") == "agent_message" and isinstance(item.get("text"), str):
                    candidates.append(item["text"].strip())
        for candidate in reversed(candidates):
            try:
                payload = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            files = payload.get("files")
            if not isinstance(files, list):
                continue
            result: dict[str, str] = {}
            for item in files:
                if not isinstance(item, dict):
                    return {}
                path, content = item.get("path"), item.get("content")
                if not isinstance(path, str) or not isinstance(content, str):
                    return {}
                if path in result or len(content) > 500_000:
                    return {}
                result[path] = content
            if result:
                return result
        return {}
