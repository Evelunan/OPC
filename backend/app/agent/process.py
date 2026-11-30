"""Bounded subprocess execution inside one generated project."""

import asyncio
import os
import shutil
import signal
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.core.config import safe_project_file

SAFE_EXECUTABLES = {
    "uv",
    "python",
    "python3",
    "node",
    "npm",
    "npx",
    "go",
    "dotnet",
    "java",
    "mvn",
    "gradle",
    "codex",
    "aider",
}


def resolve_command(args: list[str]) -> list[str]:
    if not args:
        raise ValueError("Empty command")
    name = Path(args[0]).stem.casefold()
    if name not in SAFE_EXECUTABLES:
        raise ValueError(f"Unsupported executable: {name}")
    executable = shutil.which(args[0])
    if executable is None:
        raise FileNotFoundError(f"Executable not found: {name}")
    return [executable, *args[1:]]


async def stop_process_tree(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    if os.name == "nt":
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/F",
            "/T",
            "/PID",
            str(process.pid),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await killer.wait()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    await process.wait()


async def run_command(
    args: list[str],
    workspace: Path,
    cwd: str = ".",
    timeout_seconds: int = 180,
    env: dict[str, str] | None = None,
    stdin: str | None = None,
    on_log: Callable[[str], Awaitable[None]] | None = None,
    max_output_chars: int = 20000,
) -> tuple[int, str]:
    target = safe_project_file(workspace, cwd)
    if not target.is_dir():
        raise ValueError("Command working directory is missing")
    command = resolve_command(args)
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=target,
        env=env,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        limit=2_000_000,
        **({"start_new_session": True} if os.name != "nt" else {}),
    )
    output: list[str] = []

    async def collect() -> None:
        assert process.stdout is not None
        async for data in process.stdout:
            line = data.decode("utf-8", errors="replace").rstrip()
            output.append(line)
            if on_log:
                await on_log(line)

    try:
        if stdin is not None and process.stdin:
            process.stdin.write(stdin.encode("utf-8"))
            await process.stdin.drain()
            process.stdin.close()
        await asyncio.wait_for(asyncio.gather(collect(), process.wait()), timeout=timeout_seconds)
    except (TimeoutError, asyncio.CancelledError):
        await stop_process_tree(process)
        raise
    return process.returncode or 0, "\n".join(output)[-max_output_chars:]
