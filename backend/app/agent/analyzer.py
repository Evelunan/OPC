"""Structured PRD extraction through the configured model proxy."""

import asyncio
from pathlib import Path

import instructor

from app.agent.models import AnalyzedPRD, ArchitectureIR, ModuleSpec
from app.llm.gateway import LLMGateway

PROMPTS = Path(__file__).parent / "prompts"


def prompt(name: str, **values: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8").format(**values)


async def _extract_chunk(gateway: LLMGateway, model: str, text: str) -> AnalyzedPRD:
    async with gateway.client() as client:
        structured = instructor.from_openai(client, mode=instructor.Mode.JSON)
        return await structured.chat.completions.create(
            model=model,
            response_model=AnalyzedPRD,
            max_retries=2,
            messages=[{"role": "user", "content": prompt("analyze.md", prd_text=text)}],
        )


async def analyze_prd(gateway: LLMGateway, model: str, text: str) -> AnalyzedPRD:
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in text.splitlines():
        if size + len(line) > 2200 and current:
            chunks.append("\n".join(current))
            current = []
            size = 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    parts = []
    for chunk in chunks:
        parts.append(await _extract_chunk(gateway, model, chunk))
    roles = list(dict.fromkeys(role for part in parts for role in part.roles))
    modules: list[ModuleSpec] = []
    by_name: dict[str, ModuleSpec] = {}
    for part in parts:
        for module in part.modules:
            key = module.name.casefold()
            if key in by_name:
                existing = by_name[key]
                existing.features.extend(module.features)
                existing.owned_entities = list(
                    dict.fromkeys(existing.owned_entities + module.owned_entities)
                )
                existing.merged_from = list(
                    dict.fromkeys(existing.merged_from + module.merged_from)
                )
            else:
                by_name[key] = module
                modules.append(module)
    for module_index, module in enumerate(modules, 1):
        module.id = f"module-{module_index}"
    feature_index = 0
    for module in modules:
        for feature in module.features:
            feature_index += 1
            feature.id = f"feature-{feature_index}"
    return AnalyzedPRD(
        title=parts[0].title,
        summary=" ".join(part.summary for part in parts),
        roles=roles,
        modules=modules,
        explicit_constraints=list(
            dict.fromkeys(item for part in parts for item in part.explicit_constraints)
        ),
    )


async def design_architecture(
    gateway: LLMGateway, model: str, environment: str, requirements: str, stubs: str, notes: str
) -> ArchitectureIR:
    request = prompt(
        "architecture.md",
        environment=environment,
        requirements=requirements,
        stubs=stubs,
        notes=notes,
    )
    async with gateway.client() as client:
        structured = instructor.from_openai(client, mode=instructor.Mode.JSON)
        return await structured.chat.completions.create(
            model=model,
            response_model=ArchitectureIR,
            max_retries=2,
            messages=[{"role": "user", "content": request}],
        )


async def load_prompt(name: str) -> str:
    return await asyncio.to_thread((PROMPTS / name).read_text, encoding="utf-8")
