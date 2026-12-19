"""Intent taxonomy v1 (contract §8.3; codes are frozen) and how a ticket gets its type."""

import asyncio

import structlog

from opsdesk.ai.public import suggest_intents
from opsdesk.cases.schemas import CreateTicket, Intent, IntentCode, IntentSource, IntentSuggestion

log = structlog.get_logger(__name__)

_TAXONOMY: list[tuple[IntentCode, str, str, str | None, str]] = [
    ("cancellation", "Cancellation", "Cancel a booking under its policy.", None, "Please cancel this hotel"),
    (
        "cancellation_waiver",
        "Cancellation waiver",
        "Cancel and ask the supplier to waive the charge.",
        "cancellation",
        "Cancel without charges, the flight was cancelled",
    ),
    ("amendment_dates", "Date change", "Move the stay to other dates.", None, "Shift check-in by two days"),
    ("amendment_name", "Name correction", "Correct a traveller's name.", None, "The surname is misspelt"),
    ("amendment_room", "Room change", "Change the room type or occupancy.", None, "Add a child to the room"),
    ("refund_status", "Refund status", "Where a refund is.", None, "The refund has not arrived"),
    ("refund_dispute", "Refund dispute", "Disagreement about an amount.", "refund_status", "The refund is short"),
    ("reconfirmation", "Reconfirmation", "Check the hotel holds the booking.", None, "Please reconfirm the stay"),
    ("special_request", "Special request", "A preference for the stay.", None, "High floor, late check-in"),
    ("special_assistance", "Special assistance", "Accessibility or medical needs.", None, "Wheelchair needed"),
    ("no_show", "No-show", "The guest did not arrive.", None, "Guest marked as no-show by mistake"),
    (
        "overbooking_relocation",
        "Overbooking",
        "The hotel cannot honour the booking.",
        None,
        "The hotel says it is overbooked",
    ),
    ("payment_issue", "Payment issue", "A payment failed or was taken twice.", None, "Payment was taken twice"),
    ("invoice_request", "Invoice request", "An invoice or voucher is needed.", None, "Send the GST invoice"),
    ("disruption_flight", "Flight disruption", "A flight change affects the stay.", None, "The flight is delayed"),
    (
        "disruption_advisory",
        "Travel advisory",
        "An advisory or closure affects the trip.",
        None,
        "The airspace is closed",
    ),
    ("supplier_complaint", "Supplier complaint", "Poor service at the property.", None, "The room was not clean"),
    ("other", "Other", "None of the above.", None, "A general question"),
]
INTENTS = [
    Intent(code=code, label=label, description=description, parent_code=parent, examples=[example], active=True)
    for code, label, description, parent, example in _TAXONOMY
]

LABELS: dict[str | None, str] = {intent.code: intent.label for intent in INTENTS} | {None: "not set"}

# Below this the suggester has found no clear cue in the text, or cues for several types. On the demo tickets
# and nine invented ones, texts with a cue scored 0.46 or more and the others 0.26 or less (fastembed).
CLEAR = 0.4
SUGGEST_TIMEOUT_S = 3.0


async def suggest(text: str, booking_ref: str | None = None) -> list[IntentSuggestion]:
    found = await suggest_intents(text, booking_ref)
    return [IntentSuggestion.model_validate(entry, from_attributes=True) for entry in found]


async def decide(new: CreateTicket) -> tuple[IntentCode | None, IntentSource | None, float | None]:
    """The type of a new ticket, where it came from and, if it was suggested, the confidence.

    Without a type the ticket gets a clear suggestion. A caller who says a type was suggested is not taken at their
    word. The suggester only helps: a ticket is created without it when it fails or is slow.
    """
    if new.intent_code and new.intent_source != "suggested":
        return new.intent_code, new.intent_source or "manual", None
    try:
        async with asyncio.timeout(SUGGEST_TIMEOUT_S):
            found = await suggest(f"{new.title}\n{new.description}", new.booking_ref)
    except Exception:
        log.exception("intent_suggestion_failed")
        return new.intent_code, new.intent_code and new.intent_source, None
    if new.intent_code:
        confidence = next((entry.confidence for entry in found if entry.code == new.intent_code), None)
        return new.intent_code, "suggested" if confidence is not None else "manual", confidence
    best = found[0] if found else None
    if best is None or best.code == "other" or best.confidence < CLEAR:
        return None, None, None
    return best.code, "suggested", best.confidence
