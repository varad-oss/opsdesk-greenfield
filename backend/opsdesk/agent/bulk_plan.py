"""Bulk disruption planning (M1-22).

Produces a grounded `BulkPlan` for a travel disruption: per affected booking, inspects the booking,
cancellation policy, alternatives, flight status, and cancellation quote via `registry.execute`,
builds a recommended `ResolutionOption` and agency-facing outreach draft, persists the plan in
`agent.bulk_plan`, and logs an `AgentRun(trigger="bulk")` with its `AgentStep`s.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import text

from opsdesk.agent import adapters, nlu, persistence, registry
from opsdesk.agent.schemas import (
    AgentRun,
    AgentStep,
    BulkPlan,
    BulkPlanItem,
    ResolutionOption,
)
from opsdesk.agent.standins import standin_store, tools_for_runtime
from opsdesk.core import db, tenancy
from opsdesk.core.errors import not_found
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now
from opsdesk.core.tools import ToolSpec
from opsdesk.core.types import SourceRef

_AIRPORT_TO_CITY: dict[str, str] = {
    "DXB": "Dubai",
    "DWC": "Dubai",
    "AUH": "Abu Dhabi",
    "DOH": "Doha",
    "SIN": "Singapore",
    "HKT": "Phuket",
    "BKK": "Bangkok",
    "BOM": "Mumbai",
    "DEL": "Delhi",
}

_DISRUPTION_LABELS: dict[str, str] = {
    "airspace_closure": "Airspace closure",
    "weather": "Severe weather disruption",
    "strike": "Airline strike",
    "airline_strike": "Airline strike",
    "advisory": "Official travel advisory",
    "flight_cancellations": "Flight cancellations",
    "flight_cancellation": "Flight cancellation",
}


@dataclass
class _DisruptionInfo:
    disruption_id: str
    kind: str
    airports: list[str] = field(default_factory=list)
    affected_booking_refs: list[str] = field(default_factory=list)
    source_refs: list[SourceRef] = field(default_factory=list)
    advisory_summary: str | None = None


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return dict(value.model_dump(mode="json"))
    return {}


def _as_list(value: Any, *keys: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [_as_dict(v) for v in value]
    data = _as_dict(value)
    for key in (*keys, "items", "results", "bookings", "advisories"):
        if isinstance(data.get(key), list):
            return [_as_dict(v) for v in data[key]]
    return []


def _format_money(money: Money) -> str:
    return f"₹{money.amount_minor / 100:,.2f}"


def _dedupe_sources(sources: list[SourceRef]) -> list[SourceRef]:
    seen: set[tuple[str, str]] = set()
    out: list[SourceRef] = []
    for src in sources:
        key = (src.kind, src.ref)
        if key not in seen:
            seen.add(key)
            out.append(src)
    return out


@dataclass(frozen=True)
class _BookingMeta:
    agency_id: str
    hotel: str
    city: str
    check_in_iso: str | None
    note: str | None
    flight_carrier: str | None = None
    flight_number: str | None = None
    flight_date: str | None = None


def _extract_booking_meta(booking: dict[str, Any], booking_ref: str) -> _BookingMeta:
    """Extract normalized metadata from either real M3 `Booking` or stand-in `BookingSnapshot` shapes."""
    agency_id = str(booking.get("agency_id") or "")
    hotel = str(booking.get("hotel") or booking.get("property_name") or "").strip()
    city = str(booking.get("city") or booking.get("destination") or "").strip()
    check_in_raw = booking.get("check_in")
    note = str(booking.get("note") or booking.get("agency_notes") or "").strip() or None
    flight_carrier: str | None = None
    flight_number: str | None = None
    flight_date: str | None = None

    items = booking.get("items")
    if isinstance(items, list):
        for raw_item in items:
            item = _as_dict(raw_item)
            nested_hotel = item.get("hotel")
            if isinstance(nested_hotel, dict):
                if not hotel:
                    hotel = str(nested_hotel.get("name") or "").strip()
                if not city:
                    city = str(nested_hotel.get("city") or "").strip()
            else:
                if not hotel:
                    hotel = str(item.get("hotel_name") or item.get("property_name") or item.get("hotel") or "").strip()
                if not city:
                    city = str(item.get("city") or item.get("destination") or "").strip()
            if not check_in_raw and item.get("check_in"):
                check_in_raw = item.get("check_in")

            nested_flight = item.get("flight")
            if isinstance(nested_flight, dict) and not flight_carrier:
                c = str(nested_flight.get("carrier") or "").strip().upper()
                n = str(nested_flight.get("number") or "").strip()
                if c and n:
                    flight_carrier = c
                    flight_number = n
                    dep = nested_flight.get("departure_at")
                    if isinstance(dep, str) and len(dep) >= 10:
                        flight_date = dep[:10]

    check_in_iso: str | None = None
    if isinstance(check_in_raw, str) and len(check_in_raw) >= 10:
        check_in_iso = check_in_raw[:10]
    elif isinstance(check_in_raw, datetime):
        check_in_iso = check_in_raw.date().isoformat()

    return _BookingMeta(
        agency_id=agency_id,
        hotel=hotel or booking_ref,
        city=city,
        check_in_iso=check_in_iso,
        note=note,
        flight_carrier=flight_carrier,
        flight_number=flight_number,
        flight_date=flight_date,
    )


def _policy_charge_tier_hours(policy: dict[str, Any] | None) -> tuple[Money | None, str, float | None]:
    if not policy:
        return None, "current policy tier", None
    hours_raw = policy.get("hours_until_check_in")
    hours = float(hours_raw) if isinstance(hours_raw, (int, float)) else None
    current_tier = policy.get("current_tier")
    if isinstance(current_tier, dict):
        raw_charge = current_tier.get("charge")
        charge = (
            Money.model_validate(raw_charge) if isinstance(raw_charge, dict) and "amount_minor" in raw_charge else None
        )
        tier_label = str(current_tier.get("label") or "current policy tier")
        return charge, tier_label, hours
    tiers = policy.get("tiers")
    idx = policy.get("current_tier_index")
    if isinstance(tiers, list) and isinstance(idx, int) and 0 <= idx < len(tiers):
        tier = _as_dict(tiers[idx])
        tier_label = str(tier.get("label") or "current policy tier")
        raw_charge = tier.get("charge")
        charge = (
            Money.model_validate(raw_charge) if isinstance(raw_charge, dict) and "amount_minor" in raw_charge else None
        )
        return charge, tier_label, hours
    raw_charge = policy.get("current_charge") or policy.get("charge")
    charge = Money.model_validate(raw_charge) if isinstance(raw_charge, dict) and "amount_minor" in raw_charge else None
    tier_label = str(policy.get("tier_label") or policy.get("policy_tier_label") or "current policy tier")
    return charge, tier_label, hours


def _extract_quote_id_and_charge(quote_data: dict[str, Any] | None) -> tuple[str | None, Money | None]:
    if not quote_data:
        return None, None
    quote = _as_dict(quote_data.get("quote")) if isinstance(quote_data.get("quote"), dict) else quote_data
    quote_id = str(quote.get("id") or "").strip() or None
    breakdown = _as_dict(quote.get("breakdown"))
    raw_charge = breakdown.get("charge") or quote.get("charge")
    charge = Money.model_validate(raw_charge) if isinstance(raw_charge, dict) and "amount_minor" in raw_charge else None
    return quote_id, charge


def _extract_date_change(alt_data: dict[str, Any] | None) -> dict[str, Any] | None:
    if not alt_data:
        return None
    dc = alt_data.get("date_change")
    if isinstance(dc, dict) and dc.get("available", True):
        return dc
    alternatives = alt_data.get("alternatives")
    if isinstance(alternatives, list):
        for raw in alternatives:
            alt = _as_dict(raw)
            if alt.get("kind") == "date_change" and alt.get("available", True):
                price_diff = _as_dict(alt.get("price_difference"))
                same_rate = price_diff.get("amount_minor") == 0
                desc = str(alt.get("description") or "").strip()
                return {
                    "available": True,
                    "same_rate": same_rate,
                    "description": desc,
                    "new_check_in": str(alt.get("new_check_in") or "").strip() or None,
                }
    return None


async def _load_db_disruption(principal: Principal, disruption_id: str) -> _DisruptionInfo | None:
    """Read a real M3 disruption row from `travel.disruption` via SQL without importing `travel.models`."""
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = (
                (
                    await dbs.execute(
                        text("SELECT id, kind, details FROM travel.disruption WHERE id = :id"),
                        {"id": disruption_id},
                    )
                )
                .mappings()
                .first()
            )
    if row is None:
        return None
    details = row.get("details")
    details_dict = details if isinstance(details, dict) else {}
    kind = str(details_dict.get("kind") or row.get("kind") or "advisory")
    airports = list(
        dict.fromkeys(str(a).strip().upper() for a in (details_dict.get("airports") or []) if str(a).strip())
    )
    affected = list(
        dict.fromkeys(str(ref).strip() for ref in (details_dict.get("affected_booking_refs") or []) if str(ref).strip())
    )
    raw_sources = details_dict.get("source_refs") or []
    sources: list[SourceRef] = []
    for raw_src in raw_sources:
        if isinstance(raw_src, dict):
            with contextlib.suppress(ValidationError):
                sources.append(SourceRef.model_validate(raw_src))
    return _DisruptionInfo(
        disruption_id=disruption_id,
        kind=kind,
        airports=airports,
        affected_booking_refs=affected,
        source_refs=sources,
    )


def _airport_from_synthetic_id(disruption_id: str) -> str | None:
    """Extract a known 3-letter IATA airport code from synthetic IDs like `dsr_dxb`."""
    if not disruption_id.lower().startswith("dsr_"):
        return None
    suffix = disruption_id[4:].strip().upper()
    if suffix in _AIRPORT_TO_CITY:
        return suffix
    parts = [p for p in suffix.split("_") if p]
    for part in parts:
        if part in _AIRPORT_TO_CITY:
            return part
    return None


async def _resolve_disruption(
    principal: Principal,
    disruption_id: str,
    *,
    run_id: str,
    tools: Mapping[str, ToolSpec],
) -> tuple[_DisruptionInfo, list[AgentStep]]:
    steps: list[AgentStep] = []
    info = await _load_db_disruption(principal, disruption_id)

    if info is None:
        airport = _airport_from_synthetic_id(disruption_id)
        if airport is None:
            raise not_found("disruption")
        city = _AIRPORT_TO_CITY[airport]
        # Gather confirmed bookings in the affected city via tool or stand-in store.
        booking_refs: list[tuple[str, str]] = []
        if "travel.search_bookings" in tools:
            search_call = await registry.execute(
                "travel.search_bookings",
                {"city": city},
                principal=principal,
                stage="resolve_context",
                run_id=run_id,
                tools=tools,
            )
            steps.append(search_call.step)
            if search_call.result.ok and search_call.result.data is not None:
                for b in _as_list(search_call.result.data, "bookings"):
                    status = str(b.get("status") or "confirmed").lower()
                    ref = str(b.get("ref") or b.get("booking_ref") or "").strip()
                    if ref and status == "confirmed":
                        ci = _extract_booking_meta(b, ref).check_in_iso or "9999-12-31"
                        booking_refs.append((ci, ref))

        if not booking_refs:
            for snap in standin_store().bookings.values():
                if snap.city.lower() == city.lower() and snap.status == "confirmed":
                    booking_refs.append((snap.check_in.isoformat(), snap.ref))

        booking_refs.sort(key=lambda pair: (pair[0], pair[1]))
        refs = list(dict.fromkeys(ref for _, ref in booking_refs))
        if not refs:
            raise not_found("disruption")

        info = _DisruptionInfo(
            disruption_id=disruption_id,
            kind="airspace_closure",
            airports=[airport],
            affected_booking_refs=refs,
        )

    # Enrich with active advisories for the disruption's airport(s).
    if info.airports and "travel.get_advisories" in tools:
        adv_call = await registry.execute(
            "travel.get_advisories",
            {"airport": info.airports[0]},
            principal=principal,
            stage="investigate",
            run_id=run_id,
            tools=tools,
        )
        steps.append(adv_call.step)
        if adv_call.result.ok and adv_call.result.data is not None:
            advisories = _as_list(adv_call.result.data, "advisories")
            if advisories:
                first_adv = advisories[0]
                title = str(first_adv.get("title") or "").strip()
                summary = str(first_adv.get("summary") or "").strip()
                info.advisory_summary = title or summary or None
                if "airspace" in f"{title} {summary}".lower() and info.kind == "advisory":
                    info.kind = "airspace_closure"
            info.source_refs.extend(adv_call.step.sources)

    return info, steps


async def _call_tool(
    name: str,
    args: dict[str, Any],
    *,
    principal: Principal,
    stage: Literal["resolve_context", "investigate", "plan", "reason"],
    run_id: str,
    tools: Mapping[str, ToolSpec],
) -> tuple[Any, AgentStep]:
    call = await registry.execute(
        name,
        args,
        principal=principal,
        stage=stage,
        run_id=run_id,
        tools=tools,
    )
    return (call.result.data if call.result.ok else None), call.step


def _format_check_in_horizon(hours: float | None, check_in_iso: str | None) -> str:
    if hours is not None:
        if hours < 24:
            return f"check-in in {max(1, round(hours))} hours"
        days = max(1, round(hours / 24))
        return f"check-in in {days} day{'s' if days != 1 else ''}"
    if check_in_iso:
        return f"check-in on {check_in_iso}"
    return "upcoming check-in"


async def _plan_booking_item(
    principal: Principal,
    info: _DisruptionInfo,
    booking_ref: str,
    *,
    run_id: str,
    tools: Mapping[str, ToolSpec],
) -> tuple[BulkPlanItem | None, list[AgentStep]]:
    steps: list[AgentStep] = []

    booking_data_raw, booking_step = await _call_tool(
        "travel.get_booking",
        {"booking_ref": booking_ref},
        principal=principal,
        stage="investigate",
        run_id=run_id,
        tools=tools,
    )
    steps.append(booking_step)
    if booking_data_raw is None:
        return None, steps

    booking_snap = adapters.to_booking_snapshot(booking_data_raw)
    booking = _as_dict(booking_data_raw)
    if str(booking.get("status") or "").lower() == "cancelled":
        return None, steps
    meta = _extract_booking_meta(booking, booking_ref)
    agency_id, hotel, city, check_in_iso = meta.agency_id, meta.hotel, meta.city, meta.check_in_iso

    # Parallel read-only checks + cancellation quote for this booking.
    tasks: list[tuple[str, Any]] = []
    if "travel.get_cancellation_policy" in tools:
        tasks.append(
            (
                "policy",
                _call_tool(
                    "travel.get_cancellation_policy",
                    {"booking_ref": booking_ref},
                    principal=principal,
                    stage="investigate",
                    run_id=run_id,
                    tools=tools,
                ),
            )
        )
    if "travel.find_alternatives" in tools:
        tasks.append(
            (
                "alternatives",
                _call_tool(
                    "travel.find_alternatives",
                    {"booking_ref": booking_ref},
                    principal=principal,
                    stage="plan",
                    run_id=run_id,
                    tools=tools,
                ),
            )
        )
    if "transactions.quote_operation" in tools:
        tasks.append(
            (
                "quote",
                _call_tool(
                    "transactions.quote_operation",
                    {
                        "operation_type": "cancel_booking",
                        "booking_ref": booking_ref,
                        "params": {},
                    },
                    principal=principal,
                    stage="reason",
                    run_id=run_id,
                    tools=tools,
                ),
            )
        )
    carrier = meta.flight_carrier
    flt_num = meta.flight_number
    flt_date = meta.flight_date or check_in_iso or now().date().isoformat()
    if not (carrier and flt_num) and meta.note:
        flights = nlu.extract_flights(meta.note)
        if flights:
            parts = flights[0].replace("-", " ").split()
            carrier = parts[0][:2] if parts else None
            flt_num = parts[1] if len(parts) > 1 else parts[0][2:]
    if carrier and flt_num and "travel.get_flight_status" in tools:
        tasks.append(
            (
                "flight",
                _call_tool(
                    "travel.get_flight_status",
                    {"carrier": carrier, "number": flt_num, "date": flt_date},
                    principal=principal,
                    stage="investigate",
                    run_id=run_id,
                    tools=tools,
                ),
            )
        )

    policy_dict: dict[str, Any] | None = None
    alt_dict: dict[str, Any] | None = None
    quote_dict: dict[str, Any] | None = None
    flight_dict: dict[str, Any] | None = None

    if tasks:
        results = await asyncio.gather(*(coro for _, coro in tasks))
        for (key, _), (data, step) in zip(tasks, results, strict=True):
            steps.append(step)
            if data is None:
                continue
            if key == "policy":
                adapted_pol = adapters.to_policy_output(data, booking_ref=booking_ref, booking=booking_snap)
                policy_dict = adapted_pol.model_dump(mode="json") if adapted_pol is not None else _as_dict(data)
            elif key == "alternatives":
                adapted_alt = adapters.to_alternatives_output(data, booking_ref=booking_ref, booking=booking_snap)
                alt_dict = adapted_alt.model_dump(mode="json") if adapted_alt is not None else _as_dict(data)
            elif key == "quote":
                adapted_q = adapters.to_quote_output(data)
                quote_dict = adapted_q.model_dump(mode="json") if adapted_q is not None else _as_dict(data)
            elif key == "flight":
                adapted_flt = adapters.to_flight_dict(data)
                flight_dict = adapted_flt if adapted_flt is not None else _as_dict(data)

    policy_charge, tier_label, hours_until = _policy_charge_tier_hours(policy_dict)
    quote_id, quoted_charge = _extract_quote_id_and_charge(quote_dict)
    effective_charge = quoted_charge if quoted_charge is not None else (policy_charge or Money.zero())
    date_change = _extract_date_change(alt_dict)

    disruption_label = _DISRUPTION_LABELS.get(info.kind, info.kind.replace("_", " ").capitalize())
    horizon = _format_check_in_horizon(hours_until, check_in_iso)

    flight_code: str | None = None
    flight_cancelled = False
    if flight_dict:
        carrier = str(flight_dict.get("carrier") or "").strip()
        number = str(flight_dict.get("number") or "").strip()
        flight_code = f"{carrier} {number}".strip() or None
        flight_cancelled = str(flight_dict.get("status") or "").lower() == "cancelled"

    if flight_cancelled and flight_code:
        issue = f"Flight {flight_code} cancelled; {horizon} at {hotel}"
    else:
        location = ", ".join(info.airports) if info.airports else (city or hotel)
        issue = f"{disruption_label} affecting {location}; {horizon} at {hotel}"

    issue_id = new_id("iss")
    charge_fmt = _format_money(effective_charge)

    if effective_charge.amount_minor == 0:
        recommended_option = ResolutionOption(
            id=new_id("rop"),
            issue_id=issue_id,
            kind="cancel",
            title="Free cancellation under current policy",
            explanation=(
                f"Current cancellation tier ({tier_label}) carries {charge_fmt} penalty; "
                f"booking {booking_ref} can be cancelled without a waiver."
            ),
            quote_id=quote_id,
            charge=Money.zero(),
            is_requested_action=False,
            is_retention_offer=False,
            recommended=True,
            rank=1,
        )
    else:
        cause = info.advisory_summary or disruption_label.lower()
        recommended_option = ResolutionOption(
            id=new_id("rop"),
            issue_id=issue_id,
            kind="waiver_then_cancel",
            title="Request a force-majeure waiver, then cancel",
            explanation=(
                f"Travel affected by {cause}. Current cancellation quote is {charge_fmt} ({tier_label}); "
                "request a supplier force-majeure waiver before cancelling."
            ),
            quote_id=quote_id,
            charge=effective_charge,
            is_requested_action=False,
            is_retention_offer=False,
            recommended=True,
            rank=1,
            constraints=["Requires supplier waiver approval to reduce cancellation charge to ₹0.00"],
        )

    # Agency-facing outreach draft (strictly grounded in tool outputs).
    city_label = f" in {city}" if city else ""
    if flight_cancelled and flight_code:
        lead = f"Your travellers' flight {flight_code} for booking {booking_ref} ({hotel}{city_label}) is cancelled."
    else:
        lead = (
            f"A travel disruption ({disruption_label.lower()}) is affecting booking {booking_ref} "
            f"({hotel}{city_label})."
        )

    if effective_charge.amount_minor == 0:
        action_line = f"Cancellation is currently free ({charge_fmt}) under the active policy."
    else:
        action_line = (
            f"The standard cancellation charge is currently {charge_fmt}; we can request a force-majeure "
            "charge waiver from the hotel before cancelling."
        )

    alt_line = ""
    if date_change:
        new_ci = str(date_change.get("new_check_in") or "").strip()
        desc = str(date_change.get("description") or "").strip()
        same_rate = bool(date_change.get("same_rate", False))
        if new_ci and same_rate:
            alt_line = f" Alternatively, we can move check-in to {new_ci} at the same rate."
        elif new_ci:
            alt_line = f" Alternatively, we can request a date change to {new_ci}."
        elif desc and same_rate:
            alt_line = f" Alternatively, {desc} at the same rate."
        elif desc:
            alt_line = f" Alternatively, {desc}."

    outreach_draft = f"{lead} {action_line}{alt_line} Please reply with how you would like to proceed."

    item = BulkPlanItem(
        booking_ref=booking_ref,
        agency_id=agency_id,
        issue=issue,
        recommended_option=recommended_option,
        quote_id=quote_id,
        outreach_draft=outreach_draft,
    )
    return item, steps


async def build_or_get_bulk_plan(
    principal: Principal,
    disruption_id: str,
    *,
    refresh: bool = False,
) -> BulkPlan:
    """Return the persisted bulk plan for `disruption_id`, or generate and persist a fresh one."""
    if not refresh:
        existing = await persistence.get_bulk_plan_for_disruption(principal, disruption_id)
        if existing is not None:
            return existing

    started = now()
    run_id = new_id("run")
    tools = tools_for_runtime()

    info, resolve_steps = await _resolve_disruption(principal, disruption_id, run_id=run_id, tools=tools)
    all_steps: list[AgentStep] = list(resolve_steps)

    items: list[BulkPlanItem] = []
    if info.affected_booking_refs:
        booking_results = await asyncio.gather(
            *(
                _plan_booking_item(principal, info, ref, run_id=run_id, tools=tools)
                for ref in info.affected_booking_refs
            )
        )
        for item, b_steps in booking_results:
            all_steps.extend(b_steps)
            if item is not None:
                items.append(item)

    all_sources = _dedupe_sources([*info.source_refs, *(s for step in all_steps for s in step.sources)])
    finished = now()
    plan = BulkPlan(
        id=new_id("bpl"),
        disruption_id=disruption_id,
        items=items,
        state="draft",
        created_at=finished,
    )

    decision_step = AgentStep(
        id=new_id("stp"),
        run_id=run_id,
        stage="done",
        kind="decision",
        name="bulk_plan.generate",
        summary=f"Generated bulk disruption plan {plan.id} for {disruption_id} with {len(items)} affected booking(s).",
        status="ok",
        latency_ms=max(1, int((finished - started).total_seconds() * 1000)),
        sources=all_sources,
        at=finished,
    )
    run = AgentRun(
        id=run_id,
        session_id=None,
        ticket_id=None,
        trigger="bulk",
        status="completed",
        stage="done",
        started_at=started,
        ended_at=finished,
        cost=Money.zero(),
        tokens_in=0,
        tokens_out=0,
        model_calls=0,
    )

    await persistence.upsert_run(principal, run, agency_id="")
    for step in [*all_steps, decision_step]:
        await persistence.upsert_step(principal, step, agency_id="")
    await persistence.upsert_bulk_plan(principal, plan)
    return plan
