"""Produce auditable task artifacts and a source archive."""

import asyncio
import zipfile
from pathlib import Path

from app.agent.models import AnalyzedPRD, ArchitectureIR, ModuleSpec, VerificationSummary

EXCLUDED = {"node_modules", ".venv", ".git", "__pycache__", "dist"}


def _write_package(
    workspace: Path,
    task_id: str,
    analyzed: AnalyzedPRD,
    approved: list[ModuleSpec],
    ir: ArchitectureIR,
    summary: VerificationSummary,
) -> Path:
    selected = {feature.id for module in approved for feature in module.features}
    trace = [
        "# Requirement traceability",
        "",
        "| Module | Feature | Status |",
        "| --- | --- | --- |",
    ]
    for module in analyzed.modules:
        for feature in module.features:
            status = (
                "implemented"
                if summary.passed and feature.id in selected
                else (
                    "selected, verification failed" if feature.id in selected else "user excluded"
                )
            )
            trace.append(f"| {module.name} | {feature.name} | {status} |")
    (workspace / "TRACEABILITY.md").write_text("\n".join(trace) + "\n", encoding="utf-8")
    architecture = [
        "# Architecture",
        "",
        f"Stack: {ir.chosen_stack.name}",
        "",
        ir.chosen_stack.reason,
        "",
        "## Entities",
        "",
    ]
    architecture.extend(f"- {entity.name}: {', '.join(entity.fields)}" for entity in ir.entities)
    architecture.extend(["", "## APIs", ""])
    architecture.extend(f"- {api.method} {api.path}: {api.purpose}" for api in ir.apis)
    (workspace / "ARCHITECTURE.md").write_text("\n".join(architecture) + "\n", encoding="utf-8")
    report = ["# Verification report", "", f"Passed: {summary.passed}", ""]
    report.extend(
        f"- {'PASS' if step.passed else 'FAIL'} {step.name}: {step.detail}"
        for step in summary.steps
    )
    (workspace / "VERIFICATION_REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    archive = workspace / f"{task_id}_deliverable.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for file in workspace.rglob("*"):
            if file.is_file() and file != archive and not set(file.parts).intersection(EXCLUDED):
                bundle.write(file, file.relative_to(workspace))
    return archive


async def package_project(
    workspace: Path,
    task_id: str,
    analyzed: AnalyzedPRD,
    approved: list[ModuleSpec],
    ir: ArchitectureIR,
    summary: VerificationSummary,
) -> Path:
    return await asyncio.to_thread(
        _write_package, workspace, task_id, analyzed, approved, ir, summary
    )
