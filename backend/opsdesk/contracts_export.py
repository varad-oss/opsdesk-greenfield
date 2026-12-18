"""Writes the per-module API, event and tool snapshots in contracts/ (run through `make contracts`)."""

import argparse
import json
from importlib import import_module
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from opsdesk.main import create_app
from opsdesk.modules import MODULES

METHODS = ("get", "put", "post", "delete", "patch", "options", "head", "trace")
SCHEMA_REF = "#/components/schemas/"


def _schema_refs(node: Any) -> set[str]:
    if isinstance(node, dict):
        ref = node.get("$ref")
        found = {ref.removeprefix(SCHEMA_REF)} if isinstance(ref, str) and ref.startswith(SCHEMA_REF) else set()
        return found.union(*(_schema_refs(v) for v in node.values()))
    if isinstance(node, list):
        return set().union(*(_schema_refs(v) for v in node))
    return set()


def module_openapi(spec: dict[str, Any], module: str) -> dict[str, Any]:
    """The full spec reduced to one module's operations and the schemas they reach."""
    paths: dict[str, Any] = {}
    for path, item in spec["paths"].items():
        kept = {k: v for k, v in item.items() if k not in METHODS or module in v.get("tags", [])}
        if any(k in METHODS for k in kept):
            paths[path] = kept
    available = spec.get("components", {}).get("schemas", {})
    wanted, queue = set(), _schema_refs(paths)
    while queue:
        name = queue.pop()
        if name not in wanted:
            wanted.add(name)
            queue |= _schema_refs(available[name])
    components: dict[str, Any] = {"schemas": {name: available[name] for name in sorted(wanted)}}
    # Only where used, so that one module's change never touches another module's file.
    if any("security" in op for item in paths.values() for k, op in item.items() if k in METHODS):
        components["securitySchemes"] = spec["components"]["securitySchemes"]
    return {
        "openapi": spec["openapi"],
        "info": {"title": f"OpsDesk API: {module}", "version": "1"},
        "paths": paths,
        "components": components,
    }


def module_events(module: str) -> dict[str, Any]:
    """Payload schemas by event type. A module may also export STREAM, a TypeAdapter for its SSE events."""
    events = import_module(f"opsdesk.{module}.events")
    out: dict[str, Any] = {"events": {e.event_type: e.model_json_schema() for e in events.EVENTS}}
    stream: TypeAdapter[Any] | None = getattr(events, "STREAM", None)
    if stream is not None:
        out["stream"] = stream.json_schema()
    return out


def module_tools(module: str) -> list[dict[str, Any]]:
    return [
        {
            "name": t.name,
            "version": t.version,
            "description": t.description,
            "side_effect": t.side_effect,
            "requires_consent": t.requires_consent,
            "approval_policy": t.approval_policy,
            "allowed_roles": sorted(t.allowed_roles),
            "model_visible": t.model_visible,
            "source_kind": t.source_kind,
            "input_schema": t.input_model.model_json_schema(),
            "output_schema": t.output_model.model_json_schema(mode="serialization"),
        }
        for t in import_module(f"opsdesk.{module}.tools").TOOLS
    ]


def export(out: Path) -> None:
    spec = create_app().openapi()
    for module in MODULES:
        for kind, content in (
            ("openapi", module_openapi(spec, module)),
            ("events", module_events(module)),
            ("tools", module_tools(module)),
        ):
            target = out / kind / f"{module}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    export(parser.parse_args().out)
