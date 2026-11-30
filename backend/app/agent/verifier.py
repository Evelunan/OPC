"""Build and smoke verification of a generated application."""

import asyncio
import json
import os
import socket
from pathlib import Path

import httpx

from app.agent.models import ArchitectureIR, VerificationStep, VerificationSummary
from app.agent.process import resolve_command, run_command, stop_process_tree
from app.core.config import safe_project_file


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def verify_project(workspace: Path, ir: ArchitectureIR) -> VerificationSummary:
    steps: list[VerificationStep] = []
    required = (workspace / "README.md", workspace / "start.ps1")
    missing = [path.name for path in required if not path.is_file()]
    if missing:
        return VerificationSummary(
            passed=False,
            steps=[
                VerificationStep(
                    name="project files",
                    passed=False,
                    detail=f"Missing required files: {', '.join(missing)}",
                )
            ],
        )
    selected_ids = {feature.id for module in ir.modules for feature in module.features}
    if selected_ids:
        mapping_file = workspace / ".agent_spec" / "IMPLEMENTATION_MAP.json"
        try:
            mapping = json.loads(mapping_file.read_text(encoding="utf-8"))
            if not isinstance(mapping, dict):
                raise ValueError("Implementation map must be an object")
            for feature_id in selected_ids:
                paths = mapping.get(feature_id)
                if not isinstance(paths, list) or not paths:
                    raise ValueError(f"No source files mapped for {feature_id}")
                for path in paths:
                    if (
                        not isinstance(path, str)
                        or not safe_project_file(workspace, path).is_file()
                    ):
                        raise ValueError(f"Missing source file for {feature_id}")
        except (OSError, ValueError, TypeError) as exc:
            return VerificationSummary(
                passed=False,
                steps=[VerificationStep(name="implementation map", passed=False, detail=str(exc))],
            )
    for spec in ir.build_commands:
        try:
            exit_code, output = await run_command(
                spec.args, workspace, cwd=spec.cwd, timeout_seconds=spec.timeout_seconds
            )
            passed = exit_code == 0
            steps.append(
                VerificationStep(name=" ".join(spec.args), passed=passed, detail=output[-3000:])
            )
            if not passed:
                return VerificationSummary(passed=False, steps=steps)
        except (ValueError, FileNotFoundError, TimeoutError, OSError) as exc:
            steps.append(VerificationStep(name=" ".join(spec.args), passed=False, detail=str(exc)))
            return VerificationSummary(passed=False, steps=steps)
    port = free_port()
    args = [arg.replace("{port}", str(port)) for arg in ir.start_command.args]
    if "--port" in args:
        index = args.index("--port")
        if index + 1 < len(args):
            args[index + 1] = str(port)
    target = safe_project_file(workspace, ir.start_command.cwd)
    process: asyncio.subprocess.Process | None = None
    try:
        process = await asyncio.create_subprocess_exec(
            *resolve_command(args),
            cwd=target,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            env={**os.environ, "PORT": str(port)},
            **({"start_new_session": True} if os.name != "nt" else {}),
        )
        base = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(timeout=3) as client:
            healthy = False
            for _ in range(30):
                if process.returncode is not None:
                    break
                try:
                    response = await client.get(base + ir.healthcheck_path)
                    if response.status_code == 200:
                        healthy = True
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(1)
            steps.append(
                VerificationStep(name="healthcheck", passed=healthy, detail=ir.healthcheck_path)
            )
            if not healthy:
                return VerificationSummary(passed=False, steps=steps)
            tokens: dict[str, str] = {}
            for test in ir.smoke_tests:
                headers = {}
                if test.token_from and test.token_from in tokens:
                    headers["Authorization"] = f"Bearer {tokens[test.token_from]}"
                response = await client.request(
                    test.method, base + test.path, json=test.json_body or None, headers=headers
                )
                passed = response.status_code == test.expected_status
                if test.save_token_as and passed:
                    body = response.json()
                    tokens[test.save_token_as] = body.get("access_token", "")
                steps.append(
                    VerificationStep(
                        name=f"{test.method} {test.path}",
                        passed=passed,
                        detail=f"HTTP {response.status_code}",
                    )
                )
                if not passed:
                    return VerificationSummary(passed=False, steps=steps)
    except (ValueError, FileNotFoundError, TimeoutError, OSError, httpx.HTTPError) as exc:
        steps.append(VerificationStep(name="service", passed=False, detail=str(exc)))
        return VerificationSummary(passed=False, steps=steps)
    finally:
        if process is not None:
            await stop_process_tree(process)
    return VerificationSummary(passed=True, steps=steps)
