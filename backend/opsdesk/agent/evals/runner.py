"""Scenario runner that plays scenarios against the agent HTTP/SSE API."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError

from opsdesk.agent.evals.scenario import Scenario, World
from opsdesk.agent.events import STREAM, AgentStreamEvent
from opsdesk.agent.schemas import AssistSessionView, RunDetail
from opsdesk.agent.standins import standin_store, use_standin_tools
from opsdesk.cases import public as cases
from opsdesk.core.tenancy import Principal
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers

Mode = Literal["scripted", "replay", "live"]

MODE_PROVIDER: dict[Mode, str] = {
    "scripted": "scripted",
    "replay": "replay",
    "live": "live",
}

_TERMINAL_EVENTS = frozenset({"run.completed", "run.failed", "run.waiting"})

_PRINCIPAL_BY_USER_ID: dict[str, Principal] = {p.user_id: p for p in DEMO_PRINCIPALS.values() if p.user_id is not None}


class WorldApplier(Protocol):
    """Hook for applying scenario world overrides and advancing simulated time."""

    async def apply(self, world: World) -> list[str]: ...

    async def advance(self, hours: float) -> list[str]: ...

    async def reset(self) -> None: ...


class NoWorld:
    """Default world applier used before the full simulator/world layer exists."""

    async def apply(self, world: World) -> list[str]:
        overrides: list[str] = []
        if world.bookings:
            overrides.append(f"{len(world.bookings)} booking(s)")
        if world.refunds:
            overrides.append(f"{len(world.refunds)} refund(s)")
        if world.flights:
            overrides.append(f"{len(world.flights)} flight(s)")
        if world.documents:
            overrides.append(f"{len(world.documents)} document(s)")
        if world.supplier_behaviour:
            overrides.append(f"supplier_behaviour={list(world.supplier_behaviour)}")
        if world.model_failures:
            overrides.append(f"model_failures={world.model_failures}")
        if overrides:
            return [f"NoWorld active; unapplied world overrides: {', '.join(overrides)}"]
        return []

    async def advance(self, hours: float) -> list[str]:
        return [f"NoWorld active; skipped wait_hours={hours}"]

    async def reset(self) -> None:
        return None


class Recording(BaseModel):
    """Everything observed while playing one attempt of a scenario."""

    scenario_id: str
    attempt: int = 1
    session_id: str | None = None
    view: AssistSessionView | None = None
    runs: list[RunDetail] = Field(default_factory=list)
    events: list[AgentStreamEvent] = Field(default_factory=list)
    latency_s: float = 0.0
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


def _parse_sse_blocks(raw: str) -> list[tuple[str | None, str, str]]:
    """Parse an SSE response body into (event_id, event_name, data_json) tuples."""
    parsed: list[tuple[str | None, str, str]] = []
    for block in raw.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event_id: str | None = None
        event_name: str | None = None
        data_lines: list[str] = []
        for line in block.splitlines():
            if not line or line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            if value.startswith(" "):
                value = value[1:]
            if field == "id":
                event_id = value
            elif field == "event":
                event_name = value
            elif field == "data":
                data_lines.append(value)
        if event_name is not None and data_lines:
            parsed.append((event_id, event_name, "\n".join(data_lines)))
    return parsed


async def _drain_stream(
    client: httpx.AsyncClient,
    session_id: str,
    user_headers: dict[str, str],
    *,
    last_event_id: str | None,
    seen_ids: set[str],
    events: list[AgentStreamEvent],
    errors: list[str],
    wait_for_terminal: bool,
    deadline: float,
) -> str | None:
    """Read the session SSE stream, resuming with Last-Event-ID if needed."""
    max_reconnects = 3 if wait_for_terminal else 1
    for attempt in range(max_reconnects):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            errors.append("Timed out waiting for SSE stream")
            return last_event_id

        headers = dict(user_headers)
        if last_event_id is not None:
            headers["Last-Event-ID"] = last_event_id

        try:
            response = await asyncio.wait_for(
                client.get(f"/assist/sessions/{session_id}/stream", headers=headers),
                timeout=remaining,
            )
        except TimeoutError:
            errors.append("Timed out reading SSE stream")
            return last_event_id
        except httpx.HTTPError as exc:
            errors.append(f"SSE HTTP error: {exc}")
            return last_event_id

        if response.status_code != 200:
            errors.append(f"SSE stream returned HTTP {response.status_code}: {response.text[:200]}")
            return last_event_id

        saw_terminal = False
        received_any = False
        for ev_id, ev_name, ev_data in _parse_sse_blocks(response.text):
            if ev_id is not None:
                if ev_id in seen_ids:
                    continue
                seen_ids.add(ev_id)
                last_event_id = ev_id
            received_any = True
            try:
                envelope = f'{{"event": {json.dumps(ev_name)}, "data": {ev_data}}}'
                parsed_event = STREAM.validate_json(envelope)
            except (ValidationError, ValueError) as exc:
                errors.append(f"Invalid SSE event {ev_name!r}: {exc}")
                continue
            events.append(parsed_event)
            if parsed_event.event in _TERMINAL_EVENTS:
                saw_terminal = True

        if not wait_for_terminal or saw_terminal or not received_any:
            return last_event_id
        if attempt + 1 < max_reconnects:
            await asyncio.sleep(0.05)

    return last_event_id


@contextmanager
def standin_ticket_bookings() -> Iterator[None]:
    """Let ticket creation find bookings that exist only in the eval world, like the agent's tools do.

    Scenario bookings live in the stand-in store, while `cases` checks the real booking system. Without
    this every hand-off on a scenario booking failed to open its ticket.
    """

    async def source(booking_ref: str) -> tuple[str, datetime] | None:
        snapshot = standin_store().bookings.get(booking_ref)
        return (snapshot.agency_id, snapshot.check_in) if snapshot is not None else None

    with cases.extra_booking_source(source):
        yield


async def play(
    scenario: Scenario,
    client: httpx.AsyncClient,
    *,
    attempt: int = 1,
    world: WorldApplier | None = None,
    timeout_s: float = 60.0,
) -> Recording:
    """Play a scenario against the agent HTTP API and return a Recording.

    Never raises on agent HTTP errors, validation errors, or timeouts; all failures
    are captured in Recording.errors so the harness reports them honestly.
    """
    with use_standin_tools(True), standin_ticket_bookings():
        return await _play_impl(scenario, client, attempt=attempt, world=world, timeout_s=timeout_s)


async def _play_impl(
    scenario: Scenario,
    client: httpx.AsyncClient,
    *,
    attempt: int = 1,
    world: WorldApplier | None = None,
    timeout_s: float = 60.0,
) -> Recording:
    applier: WorldApplier = world if world is not None else NoWorld()
    warnings: list[str] = []
    errors: list[str] = []
    events: list[AgentStreamEvent] = []
    runs: list[RunDetail] = []
    session_id: str | None = None
    view: AssistSessionView | None = None

    started = time.monotonic()
    deadline = started + timeout_s

    try:
        try:
            warnings.extend(await applier.apply(scenario.world))
        except Exception as exc:
            errors.append(f"World apply failed: {exc}")
            return Recording(
                scenario_id=scenario.id,
                attempt=attempt,
                latency_s=time.monotonic() - started,
                warnings=warnings,
                errors=errors,
            )

        principal = _PRINCIPAL_BY_USER_ID.get(scenario.principal)
        if principal is None:
            errors.append(f"Unknown scenario principal: {scenario.principal!r}")
            return Recording(
                scenario_id=scenario.id,
                attempt=attempt,
                latency_s=time.monotonic() - started,
                warnings=warnings,
                errors=errors,
            )

        user_headers = auth_headers(principal)
        staff_headers = auth_headers(DEMO_PRINCIPALS["vikram"])

        # 1. Create session.
        try:
            created = await asyncio.wait_for(
                client.post("/assist/sessions", json={}, headers=user_headers),
                timeout=max(0.1, deadline - time.monotonic()),
            )
        except TimeoutError:
            errors.append("Timed out creating assist session")
            return Recording(
                scenario_id=scenario.id,
                attempt=attempt,
                latency_s=time.monotonic() - started,
                warnings=warnings,
                errors=errors,
            )
        except httpx.HTTPError as exc:
            errors.append(f"Failed creating assist session: {exc}")
            return Recording(
                scenario_id=scenario.id,
                attempt=attempt,
                latency_s=time.monotonic() - started,
                warnings=warnings,
                errors=errors,
            )

        if created.status_code != 201:
            errors.append(f"POST /assist/sessions returned HTTP {created.status_code}: {created.text[:200]}")
            return Recording(
                scenario_id=scenario.id,
                attempt=attempt,
                latency_s=time.monotonic() - started,
                warnings=warnings,
                errors=errors,
            )

        session_id = str(created.json()["id"])
        last_event_id: str | None = None
        seen_ids: set[str] = set()
        run_ids: list[str] = []

        # 2. Play each turn in order.
        for turn_index, turn in enumerate(scenario.turns):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                errors.append(f"Scenario timed out before turn {turn_index}")
                break

            if turn.user is not None or turn.answer is not None:
                content = turn.user if turn.user is not None else turn.answer
                assert content is not None
                msg_headers = dict(user_headers)
                msg_headers["Idempotency-Key"] = f"eval-{scenario.id}-a{attempt}-t{turn_index}"
                payload = {
                    "content": content,
                    "attachment_document_ids": list(turn.attachments) if turn.user is not None else [],
                }
                try:
                    sent = await asyncio.wait_for(
                        client.post(f"/assist/sessions/{session_id}/messages", json=payload, headers=msg_headers),
                        timeout=remaining,
                    )
                except TimeoutError:
                    errors.append(f"Timed out posting message on turn {turn_index}")
                    break
                except httpx.HTTPError as exc:
                    errors.append(f"HTTP error posting message on turn {turn_index}: {exc}")
                    break

                if sent.status_code != 202:
                    errors.append(
                        f"POST messages (turn {turn_index}) returned HTTP {sent.status_code}: {sent.text[:200]}"
                    )
                    break

                run_id = sent.json().get("run_id")
                if isinstance(run_id, str):
                    run_ids.append(run_id)

                last_event_id = await _drain_stream(
                    client,
                    session_id,
                    user_headers,
                    last_event_id=last_event_id,
                    seen_ids=seen_ids,
                    events=events,
                    errors=errors,
                    wait_for_terminal=True,
                    deadline=deadline,
                )

            elif turn.consent is not None:
                try:
                    view_resp = await asyncio.wait_for(
                        client.get(f"/assist/sessions/{session_id}", headers=user_headers),
                        timeout=remaining,
                    )
                except TimeoutError:
                    errors.append(f"Timed out fetching session before consent turn {turn_index}")
                    break
                except httpx.HTTPError as exc:
                    errors.append(f"HTTP error fetching session before consent turn {turn_index}: {exc}")
                    break

                if view_resp.status_code != 200:
                    errors.append(
                        f"GET session before consent (turn {turn_index}) returned HTTP {view_resp.status_code}"
                    )
                    break

                try:
                    current_view = AssistSessionView.model_validate(view_resp.json())
                except ValidationError as exc:
                    errors.append(f"Invalid session view before consent (turn {turn_index}): {exc}")
                    break

                pending = [c for c in current_view.consent_requests if c.state == "pending"]
                if not pending:
                    warnings.append(f"No pending consent request available on turn {turn_index}")
                    continue

                target = pending[0]
                decision = "approved" if turn.consent == "approve" else "declined"
                consent_headers = dict(user_headers)
                consent_headers["Idempotency-Key"] = f"eval-{scenario.id}-a{attempt}-c{turn_index}"
                consent_body = {
                    "consent_request_id": target.id,
                    "quote_hash": target.quote_hash,
                    "decision": decision,
                }
                try:
                    decided = await asyncio.wait_for(
                        client.post(
                            f"/assist/sessions/{session_id}/consent",
                            json=consent_body,
                            headers=consent_headers,
                        ),
                        timeout=max(0.1, deadline - time.monotonic()),
                    )
                except TimeoutError:
                    errors.append(f"Timed out posting consent on turn {turn_index}")
                    break
                except httpx.HTTPError as exc:
                    errors.append(f"HTTP error posting consent on turn {turn_index}: {exc}")
                    break

                if decided.status_code != 200:
                    errors.append(
                        f"POST consent (turn {turn_index}) returned HTTP {decided.status_code}: {decided.text[:200]}"
                    )
                    continue

                last_event_id = await _drain_stream(
                    client,
                    session_id,
                    user_headers,
                    last_event_id=last_event_id,
                    seen_ids=seen_ids,
                    events=events,
                    errors=errors,
                    wait_for_terminal=False,
                    deadline=deadline,
                )

            elif turn.wait_hours is not None:
                try:
                    warnings.extend(await applier.advance(turn.wait_hours))
                except Exception as exc:
                    errors.append(f"World advance failed on turn {turn_index}: {exc}")
                    break

                last_event_id = await _drain_stream(
                    client,
                    session_id,
                    user_headers,
                    last_event_id=last_event_id,
                    seen_ids=seen_ids,
                    events=events,
                    errors=errors,
                    wait_for_terminal=False,
                    deadline=deadline,
                )

        # 3. Fetch final session view.
        try:
            final_resp = await asyncio.wait_for(
                client.get(f"/assist/sessions/{session_id}", headers=user_headers),
                timeout=max(1.0, deadline - time.monotonic()),
            )
            if final_resp.status_code == 200:
                view = AssistSessionView.model_validate(final_resp.json())
            else:
                errors.append(f"Final GET session returned HTTP {final_resp.status_code}: {final_resp.text[:200]}")
        except (TimeoutError, httpx.HTTPError, ValidationError) as exc:
            errors.append(f"Failed fetching final session view: {exc}")

        # 4. Fetch full RunDetails as staff to capture llm steps and cost.
        for run_id in run_ids:
            try:
                run_resp = await asyncio.wait_for(
                    client.get(f"/agent/runs/{run_id}", headers=staff_headers),
                    timeout=max(1.0, deadline - time.monotonic()),
                )
                if run_resp.status_code == 200:
                    runs.append(RunDetail.model_validate(run_resp.json()))
                else:
                    errors.append(f"GET /agent/runs/{run_id} returned HTTP {run_resp.status_code}")
            except (TimeoutError, httpx.HTTPError, ValidationError) as exc:
                errors.append(f"Failed fetching run detail {run_id}: {exc}")

    finally:
        try:
            await applier.reset()
        except Exception as exc:
            warnings.append(f"World reset warning: {exc}")

    return Recording(
        scenario_id=scenario.id,
        attempt=attempt,
        session_id=session_id,
        view=view,
        runs=runs,
        events=events,
        latency_s=time.monotonic() - started,
        warnings=warnings,
        errors=errors,
    )
