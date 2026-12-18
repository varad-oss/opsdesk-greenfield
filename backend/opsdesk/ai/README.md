# `ai`

**Owner:** M1

Model gateway, embeddings, intent suggestions and theme extraction (contract §14).
Other modules import only `opsdesk.ai.public`. Every function there is `async`.

## Model calls

```python
from opsdesk.ai.public import ChatMessage, ModelRequest, RequestMetadata, get_gateway

resp = await get_gateway().complete(ModelRequest(purpose="documents.classify", tier="fast", system="...",
                                                 messages=[ChatMessage(role="user", content=redact(text))],
                                                 metadata=RequestMetadata(module="documents")))
parsed = await get_gateway().structured(req, MySchema)   # one repair retry, then ProblemError(upstream_rejected)
```

- `purpose` must be one of the frozen names in contract §14 (`investigate.<x>` and `documents.extract.<doc_type>` are prefixes);
  anything else raises `ValueError`.
- Call `redact()` on user, document or supplier text before it goes into a request.
- Cost is metered in paise per call. With `metadata.run_id` set, the run's ₹ budget (`OPSDESK_MODEL_BUDGET_INR_PER_RUN`)
  is enforced and exceeding it raises `ProblemError("budget_exceeded")`.

## Providers (`OPSDESK_MODEL_PROVIDER`)

| Provider | Behaviour |
|---|---|
| `scripted` (tests, CI) | Looks up `(purpose, input_hash)` in `backend/opsdesk/*/fixtures/model/*.json`. A miss raises `MissingFixtureError` whose message is the fixture entry to add, plus the normalised input. |
| `replay` | Replays `OPSDESK_MODEL_REPLAY_DIR/<purpose>/<hash>.json`; if missing and a live key is configured (`OPSDESK_ANTHROPIC_API_KEY`, else `OPSDESK_OPENAI_COMPAT_BASE_URL`), calls live once and records. |
| `anthropic`, `openai_compat` | Live. Model ids come from `OPSDESK_MODEL_FAST/SMART/VISION`. |

### Scripted fixture file

Each module keeps its own fixtures, for example `backend/opsdesk/documents/fixtures/model/classify.json`:

```json
{"fixtures": [
  {"purpose": "documents.classify", "input_hash": "<sha256 from the MissingFixtureError>",
   "response": {"text": "{\"doc_type\": \"hotel_voucher\"}"}, "note": "F1 voucher"}
]}
```

`input_hash` covers the system prompt, the messages and the offered tool names, with whitespace collapsed
(`opsdesk.ai.public.input_hash(req)`). Note that `structured()` appends the schema to the system prompt, so take the hash
from the error rather than computing it by hand. `response` may also carry `tool_calls: [{name, arguments}]`.

## Embeddings, intents, themes, redaction

- `get_embedder().embed(texts)` → 384-dim vectors. `OPSDESK_EMBEDDINGS=fastembed` (bge-small-en-v1.5) or `hash` (deterministic, no download, for tests).
- `suggest_intents(text, booking_ref=None)` → `list[IntentSuggestion{code, confidence, rationale}]` over the frozen taxonomy.
  The I0 baseline uses keyword cues and the nearest labelled example; I3 adds kNN with an LLM fallback.
- `extract_themes(items, existing)` → `list[ThemeAssignment{ticket_id, theme_label, confidence}]`; I0 baseline is one theme
  per intent, reusing an existing theme's label when it names the same thing.
- `redact(text)` masks emails, phone and card-like numbers, PAN and passport-like numbers; keeps booking refs, ticket numbers,
  PNRs, dates and amounts.
