# core: optional module hooks

**Type:** additive · **Owner:** M2 · **Contract sections:** 1.2, 10

`opsdesk/<m>/events.py` may define two more names:

- `SUBSCRIPTIONS: list[tuple[str, Handler]]`: event patterns this module handles, for example
  `("supply.waiver.*", on_waiver)`. `main.py` registers them, so no module needs to edit it.
- `STREAM: TypeAdapter`: schema of the module's SSE events, exported under the `stream` key of
  `contracts/events/<m>.json` (used by `agent`, contract section 10.3).

Handlers run as a `system` principal scoped to the event's agency. Until the outbox relay (M2-05) they are
called in process right after commit, so write them to be idempotent from the start.
