"""Regenerate deterministic scripted model fixtures from human-authored YAML cases.

Usage: `cd backend && uv run python -m opsdesk.agent.fixtures`
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from opsdesk.agent.nlu import NluParseOutput, build_structured_request
from opsdesk.ai.public import input_hash

MODEL_FIXTURES_DIR = Path(__file__).resolve().parent / "model"
NLU_CASES_PATH = MODEL_FIXTURES_DIR / "nlu_cases.yaml"
NLU_JSON_PATH = MODEL_FIXTURES_DIR / "nlu.json"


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


def generate(cases_path: Path = NLU_CASES_PATH, out_path: Path = NLU_JSON_PATH) -> Path:
    rendered = render_nlu_fixtures(cases_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    return out_path


def main() -> int:
    written = generate()
    count = len(json.loads(written.read_text(encoding="utf-8"))["fixtures"])
    print(f"Wrote {count} scripted NLU fixtures to {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
