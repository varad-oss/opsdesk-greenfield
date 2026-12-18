"""Intent taxonomy v1 (contract §8.3; codes are frozen) and the placeholder suggester."""

import re

from opsdesk.cases.schemas import Intent, IntentCode, IntentSuggestion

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

# First match wins within a word; several intents can match one text.
_KEYWORDS: list[tuple[IntentCode, str]] = [
    ("refund_status", "refund"),
    ("cancellation", "cancel"),
    ("reconfirmation", "reconfirm"),
    ("overbooking_relocation", "overbook"),
    ("invoice_request", "invoice"),
    ("payment_issue", "payment"),
    ("disruption_flight", "flight"),
    ("disruption_advisory", "airspace"),
    ("amendment_name", "name"),
    ("amendment_dates", "date"),
]


def suggest_placeholder(text: str) -> list[IntentSuggestion]:
    """Keyword matching, until ai.public.suggest_intents replaces it (M2-09). Confidences are fixed, not measured."""
    found = [
        IntentSuggestion(code=code, confidence=0.5, rationale=f'Placeholder match on the word "{word}".')
        for code, word in _KEYWORDS
        if re.search(rf"\b{word}", text, re.IGNORECASE)
    ]
    return found[:3] or [IntentSuggestion(code="other", confidence=0.1, rationale="No keyword matched.")]
