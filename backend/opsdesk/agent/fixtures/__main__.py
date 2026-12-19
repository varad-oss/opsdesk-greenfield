"""Regenerate deterministic scripted model fixtures from human-authored YAML cases.

Usage: `cd backend && uv run python -m opsdesk.agent.fixtures`
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from opsdesk.agent.nlu import NluParseOutput, build_structured_request
from opsdesk.agent.nodes.plan import PlanAdaptOutput, build_plan_adapt_structured_request
from opsdesk.ai.public import input_hash

MODEL_FIXTURES_DIR = Path(__file__).resolve().parent / "model"
NLU_CASES_PATH = MODEL_FIXTURES_DIR / "nlu_cases.yaml"
NLU_JSON_PATH = MODEL_FIXTURES_DIR / "nlu.json"
PLAN_ADAPT_CASES_PATH = MODEL_FIXTURES_DIR / "plan_adapt_cases.yaml"
PLAN_ADAPT_JSON_PATH = MODEL_FIXTURES_DIR / "plan_adapt.json"


def render_nlu_fixtures(cases_path: Path = NLU_CASES_PATH) -> str:
    """Build the canonical JSON string for `nlu.json` from `nlu_cases.yaml`."""
    raw = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{cases_path}: expected a YAML list of {{message, response}} entries")

    fixtures: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    for idx, entry in enumerate(raw):
        if not isinstance(entry, dict) or "message" not in entry or "response" not in entry:
            raise ValueError(f"{cases_path}[{idx}]: entry must have 'message' and 'response'")
        message = str(entry["message"])
        parsed_resp = NluParseOutput.model_validate(entry["response"])
        req = build_structured_request(message)
        key = input_hash(req)
        if key in seen_hashes:
            raise ValueError(f"{cases_path}[{idx}]: duplicate message hash for {message!r}")
        seen_hashes.add(key)

        item: dict[str, Any] = {
            "purpose": "nlu.parse",
            "input_hash": key,
            "response": {"text": parsed_resp.model_dump_json()},
        }
        if entry.get("note"):
            item["note"] = str(entry["note"])
        fixtures.append(item)

    payload = {"fixtures": fixtures}
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def render_plan_adapt_fixtures(cases_path: Path = PLAN_ADAPT_CASES_PATH) -> str:
    """Build the canonical JSON string for `plan_adapt.json` from `plan_adapt_cases.yaml`."""
    raw = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{cases_path}: expected a YAML list of {{payload, response}} entries")

    fixtures: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    for idx, entry in enumerate(raw):
        if not isinstance(entry, dict) or "payload" not in entry or "response" not in entry:
            raise ValueError(f"{cases_path}[{idx}]: entry must have 'payload' and 'response'")
        payload_data = entry["payload"]
        parsed_resp = PlanAdaptOutput.model_validate(entry["response"])
        req = build_plan_adapt_structured_request(payload_data)
        key = input_hash(req)
        if key in seen_hashes:
            raise ValueError(f"{cases_path}[{idx}]: duplicate plan.adapt hash")
        seen_hashes.add(key)

        item: dict[str, Any] = {
            "purpose": "plan.adapt",
            "input_hash": key,
            "response": {"text": parsed_resp.model_dump_json()},
        }
        if entry.get("note"):
            item["note"] = str(entry["note"])
        fixtures.append(item)

    payload = {"fixtures": fixtures}
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def generate(cases_path: Path = NLU_CASES_PATH, out_path: Path = NLU_JSON_PATH) -> Path:
    rendered = render_nlu_fixtures(cases_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    return out_path


def generate_plan_adapt(cases_path: Path = PLAN_ADAPT_CASES_PATH, out_path: Path = PLAN_ADAPT_JSON_PATH) -> Path:
    rendered = render_plan_adapt_fixtures(cases_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    return out_path


def main() -> int:
    nlu_out = generate()
    nlu_count = len(json.loads(nlu_out.read_text(encoding="utf-8"))["fixtures"])
    print(f"Wrote {nlu_count} scripted NLU fixtures to {nlu_out}")

    plan_out = generate_plan_adapt()
    plan_count = len(json.loads(plan_out.read_text(encoding="utf-8"))["fixtures"])
    print(f"Wrote {plan_count} scripted plan.adapt fixtures to {plan_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
