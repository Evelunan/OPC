"""Inspect local tools before proposing an executable target stack."""

import asyncio
import shutil

TOOLS = ("uv", "python", "node", "npm", "npx", "git", "dotnet", "go", "java", "codex")


async def probe_environment() -> dict[str, str | None]:
    return await asyncio.to_thread(lambda: {name: shutil.which(name) for name in TOOLS})
