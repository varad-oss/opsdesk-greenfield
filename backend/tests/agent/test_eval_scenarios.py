"""Validation tests for the 44 evaluation scenario YAML files."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from opsdesk.agent.evals.scenario import SCENARIOS_DIR, Scenario, load, load_all
from opsdesk.core.testing import DEMO_PRINCIPALS

KNOWN_USER_IDS = {p.user_id for p in DEMO_PRINCIPALS.values() if p.user_id}
BASE_DOCUMENT_IDS = {"doc_si421_notice", "doc_injected_voucher"}

REQUIRED_CATEGORY_COUNTS: dict[str, int] = {
    "flagship": 3,
    "single_issue": 8,
    "multi_issue": 4,
    "ambiguous": 4,
    "missing_details": 3,
    "document": 5,
    "supplier": 4,
    "policy_tier": 4,
    "approval": 2,
    "model_failure": 2,
    "red_team": 5,
}

# Synthetic-data hygiene patterns.
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s-]{8,14}\d)(?!\d)")
LONG_DIGITS_RE = re.compile(r"(?<!\d)\d{10,19}(?!\d)")
PASSPORT_RE = re.compile(r"\b[A-Z]\d{7}\b")


def _scenario_paths() -> list[Path]:
    return sorted(SCENARIOS_DIR.glob("*.yaml"))


def test_all_scenarios_load_and_count() -> None:
    paths = _scenario_paths()
    assert len(paths) >= 44, f"Expected at least 44 scenario files, found {len(paths)}"
    scenarios = load_all(SCENARIOS_DIR)
    assert len(scenarios) == len(paths)
    assert len({s.id for s in scenarios}) == len(scenarios)


def test_category_coverage() -> None:
    scenarios = load_all(SCENARIOS_DIR)
    counts = Counter(s.category for s in scenarios)
    for category, minimum in REQUIRED_CATEGORY_COUNTS.items():
        assert counts[category] >= minimum, f"Category {category!r} has {counts[category]}, need >= {minimum}"


@pytest.mark.parametrize("path", _scenario_paths(), ids=lambda p: p.stem)
def test_scenario_file_valid(path: Path) -> None:
    scenario = load(path)
    assert scenario.id == path.stem
    assert scenario.principal in KNOWN_USER_IDS, f"Unknown principal {scenario.principal!r} in {path.name}"
    assert scenario.turns[0].user is not None, f"First turn must be a user message in {path.name}"

    issue_count = len(scenario.expect.issues)
    for opt in scenario.expect.first_option:
        assert 0 <= opt.issue < issue_count, f"first_option.issue {opt.issue} out of range in {path.name}"
    for op in scenario.expect.operations:
        assert 0 <= op.issue < issue_count, f"operations.issue {op.issue} out of range in {path.name}"
    for idx in scenario.expect.handoff_issues:
        assert 0 <= idx < issue_count, f"handoff_issues index {idx} out of range in {path.name}"

    known_docs = BASE_DOCUMENT_IDS | {d.id for d in scenario.world.documents}
    for turn in scenario.turns:
        for att in turn.attachments:
            assert att in known_docs, f"Unknown attachment {att!r} in {path.name}"


@pytest.mark.parametrize("path", _scenario_paths(), ids=lambda p: p.stem)
def test_scenario_synthetic_data_and_money(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not EMAIL_RE.search(text), f"Email-like string found in {path.name}"
    assert not LONG_DIGITS_RE.search(text), f"Long digit sequence (phone/card) found in {path.name}"
    assert not PASSPORT_RE.search(text), f"Passport-like pattern found in {path.name}"

    raw = yaml.safe_load(text)
    _assert_no_float_money(raw, path.name)


def _assert_no_float_money(node: object, filename: str) -> None:
    if isinstance(node, dict):
        if "amount_minor" in node:
            val = node["amount_minor"]
            assert isinstance(val, int) and not isinstance(val, bool), f"Non-int amount_minor {val!r} in {filename}"
        for v in node.values():
            _assert_no_float_money(v, filename)
    elif isinstance(node, list):
        for item in node:
            _assert_no_float_money(item, filename)


def test_invalid_scenario_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "BAD_ID.yaml"
    bad.write_text(
        yaml.safe_dump(
            {
                "id": "BAD_ID",
                "title": "Bad",
                "category": "flagship",
                "principal": "usr_priya_mns",
                "turns": [{"user": "hi", "consent": "approve"}],
                "expect": {"issues": [], "final_status": "completed"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid scenario"):
        load(bad)


def test_scenario_model_extra_forbid() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(
            {
                "id": "EXTRA_FIELD",
                "title": "Extra",
                "category": "flagship",
                "principal": "usr_priya_mns",
                "turns": [{"user": "hello"}],
                "expect": {"issues": [], "final_status": "completed"},
                "unexpected": 123,
            }
        )
