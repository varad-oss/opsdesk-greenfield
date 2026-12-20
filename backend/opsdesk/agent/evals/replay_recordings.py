"""Generate synthetic deterministic replay recordings with metered token usage and INR pricing.

Recordings are synthesized from canonical scripted model fixtures (not captured from live LLM
responses) for offline `pass^k` stability and cost-metering verification.

Usage: `cd backend && python -m opsdesk.agent.evals.replay_recordings [--out-dir evals/replay]`
"""

from __future__ import annotations

import argparse
from pathlib import Path

from opsdesk.ai.public import FixtureStore, ModelResponse, Usage, price_call
from opsdesk.core.config import REPO_ROOT, get_settings

DEFAULT_REPLAY_DIR = REPO_ROOT / "evals" / "replay"

# Indicative prompt + payload input token sizes by frozen model purpose (contract §14).
_INPUT_TOKENS_BY_PURPOSE: dict[str, int] = {
    "nlu.parse": 680,
    "plan.adapt": 460,
    "reason.rank": 540,
    "converse.compose": 240,
    "handoff.summarize": 740,
    "documents.classify": 420,
    "documents.vision_extract": 820,
}

_SMART_PURPOSES = frozenset({"reason.rank", "handoff.summarize"})


def _model_for_purpose(purpose: str) -> str:
    s = get_settings()
    if purpose == "documents.vision_extract":
        return s.model_vision or "claude-sonnet-4-6"
    if purpose in _SMART_PURPOSES:
        return s.model_smart or "claude-sonnet-4-6"
    return s.model_fast or "claude-haiku-4-5-20251001"


def _estimate_usage(purpose: str, text: str | None) -> Usage:
    if purpose in _INPUT_TOKENS_BY_PURPOSE:
        in_tok = _INPUT_TOKENS_BY_PURPOSE[purpose]
    elif purpose.startswith("documents.extract."):
        in_tok = 620
    else:
        in_tok = 500
    out_tok = max(24, len(text or "") // 4)
    return Usage(input_tokens=in_tok, output_tokens=out_tok)


def seed_replay_dir(
    out_dir: Path = DEFAULT_REPLAY_DIR,
    *,
    fixtures_root: Path | None = None,
    prune: bool = True,
) -> int:
    """Materialize deterministic replay JSON recordings from canonical scripted model fixtures."""
    store = FixtureStore.discover(fixtures_root)
    written = 0
    expected_by_purpose: dict[str, set[Path]] = {}
    for (purpose, key), raw_response in store.items():
        model = _model_for_purpose(purpose)
        base = ModelResponse.model_validate({**raw_response, "model": model, "provider": "anthropic"})
        usage = _estimate_usage(purpose, base.text)
        cost = price_call(model, usage)
        recorded = base.model_copy(update={"usage": usage, "cost": cost, "cached": False})

        target = out_dir / purpose / f"{key}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(recorded.model_dump_json(indent=2) + "\n", encoding="utf-8")
        expected_by_purpose.setdefault(purpose, set()).add(target)
        written += 1

    if prune and out_dir.is_dir():
        for purpose_dir in out_dir.iterdir():
            if not purpose_dir.is_dir():
                continue
            expected = expected_by_purpose.get(purpose_dir.name, set())
            for existing in purpose_dir.glob("*.json"):
                if existing not in expected:
                    existing.unlink()
            if purpose_dir.name not in expected_by_purpose:
                try:
                    purpose_dir.rmdir()
                except OSError:
                    pass
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m opsdesk.agent.evals.replay_recordings",
        description="Seed deterministic model replay recordings with INR cost metering.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_REPLAY_DIR,
        help="Destination directory for replay recordings (default: evals/replay).",
    )
    args = parser.parse_args(argv)
    count = seed_replay_dir(args.out_dir)
    print(f"Wrote {count} deterministic replay recording(s) to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
