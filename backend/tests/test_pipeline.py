import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.agent.models import (
    AnalyzedPRD,
    ApiSpec,
    ArchitectureIR,
    CommandSpec,
    FeatureSpec,
    ModuleSpec,
    RouteSpec,
    TechOption,
    VerificationStep,
    VerificationSummary,
)
from app.main import app


def wait_status(client: TestClient, task_id: str, expected: str) -> dict:
    for _ in range(100):
        task = client.get(f"/api/tasks/{task_id}").json()
        if task["status"] == expected:
            return task
        if task["status"] == "failed":
            raise AssertionError(f"Pipeline failed: {task['snapshot']}")
        time.sleep(0.05)
    raise AssertionError(f"Task did not reach {expected}")


def test_human_gates_resume_after_restart(tmp_path: Path, monkeypatch) -> None:
    import app.agent.graph as graph_module
    import app.core.config as config_module
    import app.main as main_module

    monkeypatch.setattr(main_module, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config_module, "PROJECTS_DIR", tmp_path / "projects")

    async def models(_self, refresh: bool = False) -> list[str]:
        return ["test-model"]

    async def analyze(_gateway, _model: str, _text: str) -> AnalyzedPRD:
        return AnalyzedPRD(
            title="Sample application",
            summary="A generic sample",
            roles=["operator"],
            modules=[
                ModuleSpec(
                    id="m1",
                    name="Records",
                    owned_entities=["Record"],
                    features=[
                        FeatureSpec(
                            id="f1",
                            name="Create record",
                            description="Store a record",
                            referenced_entities=["Category"],
                        )
                    ],
                ),
                ModuleSpec(
                    id="m2",
                    name="Lookup",
                    owned_entities=["Category"],
                    features=[
                        FeatureSpec(
                            id="f2",
                            name="Assign category",
                            description="Link a category",
                            referenced_entities=["Category"],
                        )
                    ],
                ),
            ],
        )

    async def architect(_gateway, _model, _env, requirements, _stubs, _notes):
        import json

        modules = [ModuleSpec.model_validate(item) for item in json.loads(requirements)]
        stack = TechOption(
            id="python",
            name="Python",
            frontend="HTML",
            backend="FastAPI",
            database="SQLite",
            reason="Available locally",
            available=True,
        )
        return ArchitectureIR(
            project_name="Sample application",
            application_type="web",
            chosen_stack=stack,
            roles=["operator"],
            modules=modules,
            entities=[],
            apis=[ApiSpec(method="GET", path="/api/health", purpose="Health")],
            routes=[RouteSpec(path="/", title="Home")],
            build_commands=[CommandSpec(args=["python", "--version"])],
            start_command=CommandSpec(args=["python", "-m", "http.server", "{port}"]),
            healthcheck_path="/",
            smoke_tests=[],
        )

    async def code(_self, workspace, _prompt, _model, _on_log):
        (workspace / "README.md").write_text("Runnable sample", encoding="utf-8")
        return 0, "ok"

    async def verify(_workspace, _ir):
        return VerificationSummary(
            passed=True, steps=[VerificationStep(name="mock", passed=True, detail="ok")]
        )

    monkeypatch.setattr(graph_module.LLMGateway, "list_models", models)
    monkeypatch.setattr(graph_module, "analyze_prd", analyze)
    monkeypatch.setattr(graph_module, "design_architecture", architect)
    monkeypatch.setattr(graph_module.CodexCliAdapter, "run_task", code)
    monkeypatch.setattr(graph_module, "verify_project", verify)

    with TestClient(app) as client:
        created = client.post(
            "/api/tasks", data={"selected_model": "test-model", "text": "Build a record app"}
        )
        assert created.status_code == 202, created.text
        task_id = created.json()["task_id"]
        task = wait_status(client, task_id, "waiting_scope_approval")
        assert task["snapshot"]["analyzed"]["modules"]

    with TestClient(app) as client:
        response = client.post(
            f"/api/tasks/{task_id}/approve-scope",
            json={"selected_feature_ids": ["f1"], "notes": "Keep it small"},
        )
        assert response.status_code == 202, response.text
        task = wait_status(client, task_id, "waiting_architecture_approval")
        assert task["snapshot"]["stub_entities"][0]["name"] == "Category"
        ir = task["snapshot"]["architecture_ir"]

    with TestClient(app) as client:
        response = client.post(
            f"/api/tasks/{task_id}/approve-architecture", json={"architecture_ir": ir}
        )
        assert response.status_code == 202, response.text
        task = wait_status(client, task_id, "completed")
        assert task["snapshot"]["deliverable_zip_path"]
        assert client.get(f"/api/tasks/{task_id}/download").status_code == 200
