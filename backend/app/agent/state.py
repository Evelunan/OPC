"""LangGraph state contract."""

from typing import Any, TypedDict


class PipelineState(TypedDict, total=False):
    task_id: str
    selected_model: str
    prd_path: str
    prd_filename: str
    workspace_dir: str
    parsed_markdown: str
    analyzed: dict[str, Any]
    approved_modules: list[dict[str, Any]]
    stub_entities: list[dict[str, Any]]
    user_notes: str
    env_capabilities: dict[str, str | None]
    architecture_ir: dict[str, Any]
    coding_attempts: int
    heal_round: int
    max_heal_rounds: int
    verification_passed: bool
    verification_summary: dict[str, Any]
    last_error_log: str
    deliverable_zip_path: str
