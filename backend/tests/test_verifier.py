from pathlib import Path

import pytest

from app.agent.models import ArchitectureIR, CommandSpec, TechOption
from app.agent.verifier import verify_project


def example_ir() -> ArchitectureIR:
    return ArchitectureIR(
        project_name="Example",
        application_type="web",
        chosen_stack=TechOption(
            id="python",
            name="Python",
            frontend="HTML",
            backend="Python",
            database="SQLite",
            reason="Available locally",
            available=True,
        ),
        roles=[],
        modules=[],
        entities=[],
        apis=[],
        routes=[],
        build_commands=[CommandSpec(args=["python", "--version"])],
        start_command=CommandSpec(args=["python", "-m", "http.server", "{port}"]),
        healthcheck_path="/",
    )


@pytest.mark.asyncio
async def test_verifier_checks_real_server_and_stops_it(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("Run it", encoding="utf-8")
    (tmp_path / "start.ps1").write_text("python -m http.server", encoding="utf-8")
    result = await verify_project(tmp_path, example_ir())
    assert result.passed
    assert [step.name for step in result.steps] == ["python --version", "healthcheck"]


@pytest.mark.asyncio
async def test_verifier_rejects_empty_project(tmp_path: Path) -> None:
    result = await verify_project(tmp_path, example_ir())
    assert not result.passed
    assert "README.md" in result.steps[0].detail
