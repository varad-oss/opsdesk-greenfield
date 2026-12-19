"""Intent suggestions over the frozen taxonomy (contract §8.3, §14).

I0 baseline: keyword cues plus nearest labelled example by embedding. Always returns confidence and a rationale.
"""

from pydantic import BaseModel

from opsdesk.ai.embeddings import cosine, get_embedder, tokens

# code -> (label, keyword cues, labelled examples). Codes are frozen; cues and examples are ours to tune.
INTENTS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "cancellation": (
        "Cancellation",
        ("cancel", "cancellation", "call off", "drop the booking"),
        ("Please cancel the hotel booking for next week", "Client is not travelling, cancel the stay"),
    ),
    "cancellation_waiver": (
        "Cancellation charge waiver",
        ("waive", "waiver", "force majeure", "without charge", "no penalty"),
        (
            "Can the hotel waive the cancellation fee, the flight was cancelled",
            "Ask for a fee waiver on medical grounds",
        ),
    ),
    "amendment_dates": (
        "Change of dates",
        ("change dates", "postpone", "prepone", "shift", "extend", "new dates", "move the stay"),
        ("Move the check-in two days later", "Guest wants to extend the stay by one night"),
    ),
    "amendment_name": (
        "Name correction",
        ("name correction", "spelling", "wrong name", "misspelt", "change the name"),
        ("The guest name is misspelt on the voucher", "Replace the traveller name on the booking"),
    ),
    "amendment_room": (
        "Room or board change",
        ("room type", "upgrade", "twin", "double", "breakfast", "board"),
        ("Change the room to twin beds", "Add breakfast to the booking"),
    ),
    "refund_status": (
        "Refund status",
        ("refund status", "where is the refund", "refund not received", "when will the refund"),
        ("Where is the refund for the cancelled booking", "Refund still not credited to our wallet"),
    ),
    "refund_dispute": (
        "Refund dispute",
        ("refund amount wrong", "short refund", "deducted", "dispute", "less refund"),
        ("Refund is lower than expected, too much deducted", "We dispute the cancellation charge deducted"),
    ),
    "reconfirmation": (
        "Reconfirmation",
        ("reconfirm", "confirmation number", "hotel confirmation", "is the booking confirmed"),
        ("Please reconfirm the booking with the hotel", "Need the hotel confirmation number"),
    ),
    "special_request": (
        "Special request",
        ("early check-in", "late checkout", "honeymoon", "adjoining", "high floor", "request"),
        ("Request early check-in for the guests", "Ask for adjoining rooms for the family"),
    ),
    "special_assistance": (
        "Special assistance",
        ("wheelchair", "accessible", "assistance", "disabled", "mobility", "medical needs"),
        ("Traveller needs a wheelchair-accessible room", "Arrange assistance for an elderly guest"),
    ),
    "no_show": (
        "No-show",
        ("no show", "no-show", "did not arrive", "missed check-in"),
        ("Guest could not reach the hotel, marked no-show", "Hotel charged no-show though we informed them"),
    ),
    "overbooking_relocation": (
        "Overbooking or relocation",
        ("overbooked", "relocated", "walked", "no room available", "moved to another hotel"),
        ("Hotel is overbooked and moved the guest elsewhere", "Guest was relocated to another property"),
    ),
    "payment_issue": (
        "Payment issue",
        ("payment failed", "charged twice", "double charged", "payment", "debited"),
        ("Payment was debited twice for one booking", "Payment failed but amount was deducted"),
    ),
    "invoice_request": (
        "Invoice request",
        ("invoice", "gst", "tax invoice", "bill", "receipt"),
        ("Send the GST invoice for this booking", "Need a tax invoice copy"),
    ),
    "disruption_flight": (
        "Flight disruption",
        ("flight cancelled", "flight delayed", "flight canceled", "missed connection", "airline"),
        ("Their flight got cancelled so they cannot reach the hotel", "Flight delayed, guests will arrive late"),
    ),
    "disruption_advisory": (
        "Travel advisory disruption",
        ("advisory", "airspace", "closure", "curfew", "storm", "strike", "unrest"),
        ("Airspace closure means travel cannot happen", "Government advisory against travel to the city"),
    ),
    "supplier_complaint": (
        "Supplier complaint",
        ("complaint", "dirty", "rude", "poor service", "not as described"),
        ("Guests complain the room was dirty", "Hotel staff were rude to our clients"),
    ),
    "other": ("Other", (), ("General question about our account",)),
}


class IntentSuggestion(BaseModel):
    code: str
    confidence: float
    rationale: str


_example_vectors: dict[str, list[tuple[str, list[float]]]] = {}


async def _examples() -> dict[str, list[tuple[str, list[float]]]]:
    if not _example_vectors:
        embedder = get_embedder()
        built = {}
        for code, (_, _, examples) in INTENTS.items():
            vecs = await embedder.embed(list(examples))
            built[code] = list(zip(examples, vecs, strict=True))
        _example_vectors.update(built)  # all at once: other requests must never see a part of it
    return _example_vectors


async def suggest_intents(text: str, booking_ref: str | None = None, limit: int = 3) -> list[IntentSuggestion]:
    """Top intents for free text. `booking_ref` is accepted for the contract; the baseline does not use it."""
    lowered = " " + " ".join(tokens(text)) + " "
    [query] = await get_embedder().embed([text])
    scored: list[tuple[float, str, str]] = []
    for code, examples in (await _examples()).items():
        cues = [c for c in INTENTS[code][1] if f" {' '.join(tokens(c))} " in lowered]
        best_example, best_sim = max(((ex, cosine(query, vec)) for ex, vec in examples), key=lambda p: p[1])
        score = 0.35 * min(len(cues), 2) + 0.5 * max(best_sim, 0.0)
        if cues:
            why = f"mentions {', '.join(repr(c) for c in cues[:2])}"
        else:
            why = f"closest to the example {best_example!r}"
        scored.append((score, code, why))
    scored.sort(reverse=True)
    top = [s for s in scored if s[0] > 0.15][:limit]
    if not top:
        return [IntentSuggestion(code="other", confidence=0.3, rationale="no clear cue in the text")]
    total = sum(s for s, _, _ in top) or 1.0
    return [
        IntentSuggestion(
            code=code, confidence=round(min(0.95, score / total * min(1.0, score + 0.2)), 2), rationale=why
        )
        for score, code, why in top
    ]
