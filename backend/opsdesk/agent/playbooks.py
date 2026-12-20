"""Versioned YAML playbooks per intent, validated lazily on first load against the tool catalog and DAG acyclicity."""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from opsdesk.agent.standins import tools_for_runtime

PLAYBOOKS_DIR = Path(__file__).resolve().parent / "playbooks"


class PlaybookStepDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    tool: str = Field(min_length=1)
    args: dict[str, Any] = Field(default_factory=dict)
    optional: bool = False
    depends_on: list[str] = Field(default_factory=list)


class PlaybookConsentDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required: bool = False
    conditions: list[str] = Field(default_factory=list)


class PlaybookVerificationDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str | None = None
    required: bool = False


class Playbook(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    intents: list[str] = Field(min_length=1)
    required_facts: list[str] = Field(default_factory=list)
    steps: list[PlaybookStepDef] = Field(default_factory=list)
    policy_rules: list[str] = Field(default_factory=list)
    option_generators: list[str] = Field(default_factory=list)
    consent: PlaybookConsentDef = Field(default_factory=PlaybookConsentDef)
    verification: PlaybookVerificationDef = Field(default_factory=PlaybookVerificationDef)
    follow_ups: list[str] = Field(default_factory=list)
    handoff_when: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_step_dag(self) -> Playbook:
        seen: set[str] = set()
        for step in self.steps:
            if step.id in seen:
                raise ValueError(f"Playbook '{self.id}': duplicate step id '{step.id}'")
            seen.add(step.id)

        adj: dict[str, list[str]] = {}
        for step in self.steps:
            for dep in step.depends_on:
                if dep not in seen:
                    raise ValueError(f"Playbook '{self.id}': step '{step.id}' depends on unknown step '{dep}'")
            adj[step.id] = list(step.depends_on)

        # 3-color DFS cycle detection (0=unvisited, 1=visiting, 2=visited).
        color: dict[str, int] = dict.fromkeys(adj, 0)

        def _dfs(node: str) -> None:
            color[node] = 1
            for nxt in adj[node]:
                if color[nxt] == 1:
                    raise ValueError(f"Playbook '{self.id}': dependency cycle detected involving '{node}' -> '{nxt}'")
                if color[nxt] == 0:
                    _dfs(nxt)
            color[node] = 2

        for node in adj:
            if color[node] == 0:
                _dfs(node)

        return self

    def optional_steps(self) -> dict[str, PlaybookStepDef]:
        return {step.id: step for step in self.steps if step.optional}


def validate_playbook(playbook: Playbook, known_tools: Collection[str]) -> Playbook:
    """Validate that every tool referenced by `playbook` exists in `known_tools`."""
    known = set(known_tools)
    for step in playbook.steps:
        if step.tool not in known:
            raise ValueError(f"Playbook '{playbook.id}': step '{step.id}' references unknown tool '{step.tool}'")
    if playbook.verification.tool is not None and playbook.verification.tool not in known:
        raise ValueError(
            f"Playbook '{playbook.id}': verification references unknown tool '{playbook.verification.tool}'"
        )
    return playbook


def load_playbook_from_yaml(raw_yaml: str, *, known_tools: Collection[str] | None = None) -> Playbook:
    data = yaml.safe_load(raw_yaml)
    pb = Playbook.model_validate(data)
    tools = known_tools if known_tools is not None else tools_for_runtime().keys()
    return validate_playbook(pb, tools)


def load_playbooks(
    directory: Path = PLAYBOOKS_DIR,
    *,
    known_tools: Collection[str] | None = None,
) -> dict[str, Playbook]:
    """Load and validate every `*.yaml` playbook in `directory`."""
    tools = set(known_tools) if known_tools is not None else set(tools_for_runtime().keys())
    loaded: dict[str, Playbook] = {}
    for path in sorted(directory.glob("*.yaml")):
        pb = load_playbook_from_yaml(path.read_text(encoding="utf-8"), known_tools=tools)
        if pb.id in loaded:
            raise ValueError(f"Duplicate playbook id '{pb.id}' in {path}")
        loaded[pb.id] = pb
    return loaded


_PLAYBOOKS_CACHE: dict[str, Playbook] | None = None


def get_playbooks() -> dict[str, Playbook]:
    """Lazily load and cache all bundled playbooks (avoids import-time cycle with M3 tool registry)."""
    global _PLAYBOOKS_CACHE
    if _PLAYBOOKS_CACHE is None:
        _PLAYBOOKS_CACHE = load_playbooks()
    return _PLAYBOOKS_CACHE


def __getattr__(name: str) -> Any:
    if name == "PLAYBOOKS":
        return get_playbooks()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def playbook_for_intent(intent_code: str) -> Playbook | None:
    """Return the matching playbook for an intent code, or None when no playbook exists."""
    for pb in get_playbooks().values():
        if intent_code in pb.intents:
            return pb
    return None
