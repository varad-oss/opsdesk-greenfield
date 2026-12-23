# Gemini recordings

Real model answers, recorded on 23 Dec 2026 while the 45 eval scenarios ran against Google Gemini
(`gemini-3.5-flash-lite`, free tier) through the OpenAI-compatible endpoint. Unlike `evals/replay/`,
which is generated from the scripted fixtures, nothing here was written by hand.

Each file is one model response, stored at `<purpose>/<input hash>.json`. Replaying them needs no key
and gives the same result every time:

```bash
cd backend && uv run python -m opsdesk.agent.evals --mode replay --replay-dir ../evals/replay-gemini
```

Result on 23 Dec: 33 of 45 scenarios pass, 0 hard violations, issue F1 0.88. Live, a scenario took
5.9 s at p50 and 10.8 s at p95.

A prompt or an agent change that alters a model input changes its hash, and that call then goes to
the live model. To record it, set `OPSDESK_OPENAI_COMPAT_BASE_URL`, `OPSDESK_OPENAI_COMPAT_API_KEY` and
`OPSDESK_MODEL_FAST` / `OPSDESK_MODEL_SMART` in `.env` and run the same command.

Every call in this set used the fast tier: no agent step asks for the smart tier yet.
