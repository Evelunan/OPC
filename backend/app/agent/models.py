"""Validated contracts shared by pipeline stages and HTTP responses."""

from typing import Literal

from pydantic import BaseModel, Field


class FeatureSpec(BaseModel):
    id: str
    name: str
    description: str
    priority: Literal["P0", "P1", "P2"] = "P1"
    referenced_entities: list[str] = Field(default_factory=list)
    source_excerpt: str = ""


class ModuleSpec(BaseModel):
    id: str
    name: str
    description: str = ""
    features: list[FeatureSpec] = Field(default_factory=list)
    owned_entities: list[str] = Field(default_factory=list)
    merged_from: list[str] = Field(default_factory=list)


class AnalyzedPRD(BaseModel):
    title: str
    summary: str
    roles: list[str]
    modules: list[ModuleSpec]
    explicit_constraints: list[str] = Field(default_factory=list)


class ScopeSelection(BaseModel):
    selected_feature_ids: list[str]
    notes: str = ""


class StubEntitySpec(BaseModel):
    name: str
    source_module_id: str
    required_by_feature_ids: list[str]
    fields: list[str] = Field(default_factory=lambda: ["id", "name", "code", "status"])
    seed_count: int = 3


class TechOption(BaseModel):
    id: str
    name: str
    frontend: str
    backend: str
    database: str
    reason: str
    available: bool


class EntitySpec(BaseModel):
    name: str
    fields: list[str]
    relationships: list[str] = Field(default_factory=list)
    is_stub: bool = False


class ApiSpec(BaseModel):
    method: str
    path: str
    purpose: str
    roles: list[str] = Field(default_factory=list)


class RouteSpec(BaseModel):
    path: str
    title: str
    roles: list[str] = Field(default_factory=list)


class CommandSpec(BaseModel):
    args: list[str]
    cwd: str = "."
    timeout_seconds: int = Field(default=180, ge=1, le=600)


class SmokeSpec(BaseModel):
    method: str = "GET"
    path: str
    expected_status: int = 200
    json_body: dict[str, str] = Field(default_factory=dict)
    token_from: str | None = None
    save_token_as: str | None = None


class ArchitectureIR(BaseModel):
    project_name: str
    application_type: str
    chosen_stack: TechOption
    alternatives: list[TechOption] = Field(default_factory=list)
    roles: list[str]
    modules: list[ModuleSpec]
    entities: list[EntitySpec]
    apis: list[ApiSpec]
    routes: list[RouteSpec]
    build_commands: list[CommandSpec]
    start_command: CommandSpec
    healthcheck_path: str
    smoke_tests: list[SmokeSpec] = Field(default_factory=list)
    seed_accounts: list[dict[str, str]] = Field(default_factory=list)
    notes: str = ""


class ArchitectureApproval(BaseModel):
    architecture_ir: ArchitectureIR


class VerificationStep(BaseModel):
    name: str
    passed: bool
    detail: str


class VerificationSummary(BaseModel):
    passed: bool
    steps: list[VerificationStep]
    heal_rounds: int = 0
