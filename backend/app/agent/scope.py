"""Generic scope selection and cross-module placeholder inference."""

from app.agent.models import (
    AnalyzedPRD,
    ArchitectureIR,
    ModuleSpec,
    ScopeSelection,
    StubEntitySpec,
)


def apply_scope(
    analyzed: AnalyzedPRD, selection: ScopeSelection
) -> tuple[list[ModuleSpec], list[StubEntitySpec]]:
    known = {feature.id for module in analyzed.modules for feature in module.features}
    selected = set(selection.selected_feature_ids)
    if not selected or not selected.issubset(known):
        raise ValueError("Select at least one valid feature")
    approved = [
        module.model_copy(update={"features": [f for f in module.features if f.id in selected]})
        for module in analyzed.modules
    ]
    approved = [module for module in approved if module.features]
    selected_module_ids = {module.id for module in approved}
    ownership = {
        entity.casefold(): module.id
        for module in analyzed.modules
        for entity in module.owned_entities
    }
    missing: dict[tuple[str, str], list[str]] = {}
    for module in approved:
        for feature in module.features:
            for entity in feature.referenced_entities:
                owner = ownership.get(entity.casefold())
                if owner and owner not in selected_module_ids:
                    missing.setdefault((entity, owner), []).append(feature.id)
    stubs = [
        StubEntitySpec(name=name, source_module_id=owner, required_by_feature_ids=ids)
        for (name, owner), ids in missing.items()
    ]
    return approved, stubs


def validate_architecture_scope(
    ir: ArchitectureIR, approved: list[ModuleSpec], stubs: list[StubEntitySpec]
) -> None:
    required_features = {feature.id for module in approved for feature in module.features}
    actual_features = {feature.id for module in ir.modules for feature in module.features}
    if not required_features.issubset(actual_features):
        raise ValueError("Architecture omitted approved features")
    actual_entities = {entity.name.casefold() for entity in ir.entities}
    if any(stub.name.casefold() not in actual_entities for stub in stubs):
        raise ValueError("Architecture omitted placeholder entities")
    if (
        not ir.build_commands
        or not ir.start_command.args
        or not ir.healthcheck_path.startswith("/")
    ):
        raise ValueError("Architecture lacks executable verification commands")
