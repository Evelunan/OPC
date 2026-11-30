"""LangGraph pipeline with two resumable human checkpoints."""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.agent.analyzer import analyze_prd, design_architecture, prompt
from app.agent.coding_adapter import CodexCliAdapter
from app.agent.env_probe import probe_environment
from app.agent.models import (
    AnalyzedPRD,
    ArchitectureApproval,
    ArchitectureIR,
    EntitySpec,
    ModuleSpec,
    ScopeSelection,
    VerificationSummary,
)
from app.agent.packager import package_project
from app.agent.parser import parse_prd
from app.agent.scope import apply_scope
from app.agent.state import PipelineState
from app.agent.verifier import verify_project
from app.core.config import Settings, safe_project_file
from app.core.store import TaskStore
from app.llm.gateway import LLMGateway

logger = logging.getLogger(__name__)


class Pipeline:
    def __init__(self, settings: Settings, store: TaskStore, saver: AsyncSqliteSaver) -> None:
        self.settings = settings
        self.store = store
        self.saver = saver
        self.gateway = LLMGateway(settings)
        self.adapter = CodexCliAdapter(settings)

    async def event(
        self,
        state: PipelineState,
        event_type: str,
        stage: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> None:
        await self.store.event(state["task_id"], event_type, stage, message, payload)

    async def parse(self, state: PipelineState) -> dict[str, Any]:
        await self.store.update(state["task_id"], "parsing", state)
        await self.event(state, "stage_changed", "parse_prd", "Parsing the PRD")
        text = await parse_prd(Path(state["prd_path"]))
        await self.event(state, "log", "parse_prd", f"Parsed {len(text)} characters")
        return {"parsed_markdown": text}

    async def analyze(self, state: PipelineState) -> dict[str, Any]:
        await self.store.update(state["task_id"], "analyzing", state)
        await self.event(state, "stage_changed", "analyze_requirements", "Analyzing requirements")
        result = await analyze_prd(self.gateway, state["selected_model"], state["parsed_markdown"])
        await self.event(
            state,
            "log",
            "analyze_requirements",
            f"Found {len(result.modules)} modules and {len(result.roles)} roles",
        )
        return {"analyzed": result.model_dump()}

    async def gate_a(self, state: PipelineState) -> dict[str, Any]:
        task = await self.store.get(state["task_id"])
        first_entry = task is None or task["status"] != "resuming"
        if first_entry:
            await self.store.update(state["task_id"], "waiting_scope_approval", state)
        analyzed = AnalyzedPRD.model_validate(state["analyzed"])
        payload = {
            "gate": "A",
            "title": analyzed.title,
            "summary": analyzed.summary,
            "roles": analyzed.roles,
            "modules": [module.model_dump() for module in analyzed.modules],
        }
        if first_entry:
            await self.event(state, "gate_waiting", "gate_a", "Scope approval required", payload)
        response = interrupt(payload)
        selection = ScopeSelection.model_validate(response)
        approved, stubs = apply_scope(analyzed, selection)
        await self.event(
            state,
            "log",
            "gate_a",
            f"Approved {len(approved)} modules and inferred {len(stubs)} placeholders",
        )
        return {
            "approved_modules": [module.model_dump() for module in approved],
            "stub_entities": [stub.model_dump() for stub in stubs],
            "user_notes": selection.notes,
        }

    async def architect(self, state: PipelineState) -> dict[str, Any]:
        await self.store.update(state["task_id"], "designing_architecture", state)
        await self.event(
            state, "stage_changed", "design_architecture", "Designing executable architecture"
        )
        environment = await probe_environment()
        ir = await design_architecture(
            self.gateway,
            state["selected_model"],
            json.dumps(environment, ensure_ascii=False),
            json.dumps(state["approved_modules"], ensure_ascii=False),
            json.dumps(state["stub_entities"], ensure_ascii=False),
            state.get("user_notes", ""),
        )
        ir.modules = [ModuleSpec.model_validate(item) for item in state["approved_modules"]]
        ir.roles = AnalyzedPRD.model_validate(state["analyzed"]).roles
        known_entities = {entity.name.casefold() for entity in ir.entities}
        for stub in state["stub_entities"]:
            if stub["name"].casefold() not in known_entities:
                ir.entities.append(
                    EntitySpec(name=stub["name"], fields=stub["fields"], is_stub=True)
                )
        return {"env_capabilities": environment, "architecture_ir": ir.model_dump()}

    async def gate_b(self, state: PipelineState) -> dict[str, Any]:
        task = await self.store.get(state["task_id"])
        first_entry = task is None or task["status"] != "resuming"
        if first_entry:
            await self.store.update(state["task_id"], "waiting_architecture_approval", state)
        payload = {"gate": "B", "architecture_ir": state["architecture_ir"]}
        if first_entry:
            await self.event(
                state, "gate_waiting", "gate_b", "Architecture approval required", payload
            )
        response = interrupt(payload)
        approval = ArchitectureApproval.model_validate(response)
        return {"architecture_ir": approval.architecture_ir.model_dump()}

    async def code(self, state: PipelineState) -> dict[str, Any]:
        await self.store.update(state["task_id"], "generating", state)
        workspace = Path(state["workspace_dir"])
        (workspace / ".agent_spec").mkdir(parents=True, exist_ok=True)
        (workspace / "architecture_ir.json").write_text(
            json.dumps(state["architecture_ir"], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        spec = "\n\n".join(
            [
                "# Approved project specification",
                "## Implementation instructions\n" + prompt("coding.md"),
                "## Approved modules and features\n"
                + json.dumps(state["approved_modules"], ensure_ascii=False, indent=2),
                "## Placeholder entities\n"
                + json.dumps(state["stub_entities"], ensure_ascii=False, indent=2),
                "## Architecture contract\n"
                + json.dumps(state["architecture_ir"], ensure_ascii=False, indent=2),
                "## Additional constraints\n" + state.get("user_notes", ""),
            ]
        )
        (workspace / ".agent_spec" / "SPEC.md").write_text(spec, encoding="utf-8")
        await self.event(state, "stage_changed", "code_and_build", "Generating the application")

        async def on_log(line: str) -> None:
            await self.event(state, "log", "code_and_build", line)

        exit_code, output = await self.adapter.run_task(
            workspace, spec, state["selected_model"], on_log
        )
        if "read-only sandbox" in output or "workspace runtime is unavailable" in output:
            raise PermissionError("Coding agent workspace write access is unavailable")
        if exit_code:
            return {
                "last_error_log": output,
                "coding_attempts": state.get("coding_attempts", 0) + 1,
            }
        return {"coding_attempts": state.get("coding_attempts", 0) + 1}

    async def verify(self, state: PipelineState) -> dict[str, Any]:
        await self.store.update(state["task_id"], "verifying", state)
        await self.event(state, "stage_changed", "verify_smoke", "Running build and smoke checks")
        ir = ArchitectureIR.model_validate(state["architecture_ir"])
        result = await verify_project(Path(state["workspace_dir"]), ir)
        await self.event(state, "log", "verify_smoke", f"Verification passed: {result.passed}")
        return {
            "verification_passed": result.passed,
            "verification_summary": result.model_dump(),
            "last_error_log": "\n".join(step.detail for step in result.steps if not step.passed),
        }

    async def heal(self, state: PipelineState) -> dict[str, Any]:
        current = state.get("heal_round", 0) + 1
        await self.store.update(state["task_id"], "healing", state)
        await self.event(state, "stage_changed", "heal_code", f"Repair round {current}")

        async def on_log(line: str) -> None:
            await self.event(state, "log", "heal_code", line)

        workspace = Path(state["workspace_dir"])

        def read_sources() -> str:
            parts: list[str] = []
            total = 0
            allowed = {
                ".py", ".js", ".ts", ".tsx", ".json", ".md",
                ".html", ".css", ".ps1", ".toml", ".txt",
            }
            excluded = {"input", "node_modules", "data", "uploads", "dist", "__pycache__"}
            for file in workspace.rglob("*"):
                if not file.is_file() or file.suffix.lower() not in allowed:
                    continue
                relative = file.relative_to(workspace)
                try:
                    if safe_project_file(workspace, relative.as_posix()) != file.resolve():
                        continue
                except ValueError:
                    continue
                if set(relative.parts).intersection(excluded) or file.name == ".env":
                    continue
                if file.stat().st_size > 50_000:
                    continue
                content = file.read_text(encoding="utf-8", errors="replace")
                if total + len(content) > 120_000:
                    break
                parts.append(f"### {relative.as_posix()}\n{content}")
                total += len(content)
            return "\n\n".join(parts)

        source_context = await asyncio.to_thread(read_sources)
        prompt_text = (
            prompt("heal.md", failure=state.get("last_error_log", "Unknown failure"))
            + "\n\nCurrent project source files:\n"
            + source_context
        )
        await self.adapter.run_task(
            Path(state["workspace_dir"]), prompt_text, state["selected_model"], on_log
        )
        return {"heal_round": current}

    async def package(self, state: PipelineState) -> dict[str, Any]:
        await self.store.update(state["task_id"], "packaging", state)
        await self.event(state, "stage_changed", "package_deliverables", "Packaging deliverables")
        archive = await package_project(
            Path(state["workspace_dir"]),
            state["task_id"],
            AnalyzedPRD.model_validate(state["analyzed"]),
            [ModuleSpec.model_validate(item) for item in state["approved_modules"]],
            ArchitectureIR.model_validate(state["architecture_ir"]),
            VerificationSummary.model_validate(state["verification_summary"]),
        )
        status = "completed" if state["verification_passed"] else "failed"
        await self.store.update(
            state["task_id"], status, {**state, "deliverable_zip_path": str(archive)}
        )
        await self.event(
            state,
            status,
            "package_deliverables",
            "Task completed" if status == "completed" else "Verification failed",
            {"download": str(archive)},
        )
        return {"deliverable_zip_path": str(archive)}

    def build(self):
        graph = StateGraph(PipelineState)
        graph.add_node("parse", self.parse)
        graph.add_node("analyze", self.analyze)
        graph.add_node("gate_a", self.gate_a)
        graph.add_node("architect", self.architect)
        graph.add_node("gate_b", self.gate_b)
        graph.add_node("code", self.code)
        graph.add_node("verify", self.verify)
        graph.add_node("heal", self.heal)
        graph.add_node("package", self.package)
        graph.add_edge(START, "parse")
        graph.add_edge("parse", "analyze")
        graph.add_edge("analyze", "gate_a")
        graph.add_edge("gate_a", "architect")
        graph.add_edge("architect", "gate_b")
        graph.add_edge("gate_b", "code")
        graph.add_edge("code", "verify")
        graph.add_conditional_edges(
            "verify",
            lambda state: (
                "package"
                if state.get("verification_passed")
                or state.get("heal_round", 0) >= state.get("max_heal_rounds", 2)
                else "heal"
            ),
            {"heal": "heal", "package": "package"},
        )
        graph.add_edge("heal", "verify")
        graph.add_edge("package", END)
        return graph.compile(checkpointer=self.saver)


async def invoke_resume(graph: Any, task_id: str, value: Any) -> Any:
    return await graph.ainvoke(Command(resume=value), {"configurable": {"thread_id": task_id}})
