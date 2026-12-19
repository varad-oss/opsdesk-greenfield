# Ticket types are suggested

**Type:** additive · **Owner:** M2 · **Contract sections:** 8.3, 9.1, 12

Names and shapes are unchanged.

- `POST /intents/suggest` now answers from `ai.public.suggest_intents`, with its confidence and rationale.
- A ticket created without `intent_code` gets the best suggestion when its confidence is 0.4 or more:
  `intent_source` is `suggested` and `intent_confidence` is set. Otherwise the type stays empty.
- `intent_source: "suggested"` in a create call is checked. If the suggester does not name that type, it is recorded
  as `manual`. If the suggester fails or takes over 3 s, the ticket is created without it.
- Changing the type writes the audit action `cases.intent_changed` with the old and new type, source and confidence.
- `platform.public.audit()` takes an optional `session`, to save the entry in the same transaction as the change.
- `FakeCases` does not suggest a type.
