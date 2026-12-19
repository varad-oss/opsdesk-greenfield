"""Intent suggestions over the frozen taxonomy (contract §8.3, §14).

M1-19: embedding kNN over enriched labelled examples + phrase cues with disambiguation,
falling back to ModelGateway structured output (`intents.suggest`) when confidence < 0.6.
Always returns confidence and a one-line rationale over the 18 frozen intent codes.
"""

import asyncio
import re
import weakref

from pydantic import BaseModel, Field

from opsdesk.ai.embeddings import cosine, get_embedder, tokens
from opsdesk.ai.gateway import ChatMessage, MissingFixtureError, ModelRequest, get_gateway
from opsdesk.ai.redact import redact
from opsdesk.core.errors import ProblemError

# Trigger LLM fallback when kNN + cues cannot classify with at least this confidence.
LLM_FALLBACK_THRESHOLD = 0.6
_KNN_K = 3

# code -> (label, keyword cues, labelled examples). Codes are frozen; cues and examples are ours to tune.
INTENTS: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]] = {
    "cancellation": (
        "Cancellation",
        (
            "cancel",
            "cancellation",
            "call off",
            "called off",
            "drop the booking",
            "drop the hotel",
            "terminate the stay",
        ),
        (
            "Please cancel the hotel booking for next week",
            "Client is not travelling, cancel the stay",
            "Travellers are not going anymore, cancel the reservation",
            "Drop the hotel reservation for Goa next weekend",
            "Terminate the stay, the trip has been called off",
            "Please cancel this booking immediately and confirm cancellation",
        ),
    ),
    "cancellation_waiver": (
        "Cancellation charge waiver",
        (
            "waive",
            "waiver",
            "force majeure",
            "without charge",
            "no penalty",
            "cancellation penalty",
            "medical emergency",
            "medical grounds",
            "fee waiver",
        ),
        (
            "Can the hotel waive the cancellation fee, the flight was cancelled",
            "Ask for a fee waiver on medical grounds",
            "Requesting full waiver of cancellation charges on force majeure grounds",
            "Hotel is charging 100 percent penalty, please ask if they can cancel without charge",
            "Please request supplier to waive the cancellation penalty due to medical emergency",
            "Can we get a compassionate waiver with no penalty on this cancellation",
        ),
    ),
    "amendment_dates": (
        "Change of dates",
        (
            "change dates",
            "postpone",
            "prepone",
            "shift",
            "extend",
            "new dates",
            "move the stay",
            "push check in",
            "extra night",
            "shorten the booking",
            "check out a day early",
            "reschedule the stay",
        ),
        (
            "Move the check-in two days later",
            "Guest wants to extend the stay by one night",
            "Guest needs to push check-in from 12 Jan to 15 Jan and stay one extra night",
            "Can we prepone the hotel stay by two days",
            "Traveller wants to shorten the booking and check out a day early",
            "Please postpone the reservation dates to next month",
        ),
    ),
    "amendment_name": (
        "Name correction",
        (
            "name correction",
            "spelling",
            "wrong name",
            "misspelt",
            "spelt wrong",
            "change the name",
            "typo in guest",
            "passenger name",
            "lead passenger name",
            "surname",
        ),
        (
            "The guest name is misspelt on the voucher",
            "Replace the traveller name on the booking",
            "Surname is spelt wrong on the hotel voucher, please correct it",
            "Need to update the lead passenger name on the reservation",
            "Typo in guest first name on confirmation, please fix the spelling",
            "Please amend the guest name on the hotel confirmation",
        ),
    ),
    "amendment_room": (
        "Room or board change",
        ("room type", "upgrade", "twin", "double", "breakfast", "board", "meal plan", "half board", "suite"),
        (
            "Change the room to twin beds",
            "Add breakfast to the booking",
            "Please switch the king bed room to two separate twin beds",
            "Client wants to upgrade to a suite and include breakfast",
            "Change meal plan from room-only to half board for this stay",
            "Can we convert the double room to a deluxe room with breakfast",
        ),
    ),
    "refund_status": (
        "Refund status",
        (
            "refund not received",
            "refund status",
            "where is the refund",
            "when will the refund",
            "refund has not hit",
            "refund will be credited",
            "money back",
            "refund still pending",
            "refund not credited",
        ),
        (
            "Where is the refund for the cancelled booking",
            "Refund still not credited to our wallet",
            "It has been 10 days since cancellation and the refund has not hit our wallet yet",
            "Can you check when the refund for RF-20417 will be credited",
            "Still waiting on the money back for the cancelled hotel",
            "Checking refund status, we have not received the bank transfer yet",
        ),
    ),
    "refund_dispute": (
        "Refund dispute",
        (
            "refund amount wrong",
            "short refund",
            "refund amount is short",
            "deducted",
            "deduction",
            "dispute",
            "less refund",
            "cut from our refund",
            "too much was deducted",
            "challenge this deduction",
        ),
        (
            "Refund is lower than expected, too much deducted",
            "We dispute the cancellation charge deducted",
            "We only received 12000 back instead of 18400, too much was deducted",
            "The refund amount is short by one night tariff, we challenge this deduction",
            "Why did you cut 4500 from our refund when it was inside the free window",
            "Short refund credited, please review the excess cancellation deduction",
        ),
    ),
    "reconfirmation": (
        "Reconfirmation",
        (
            "reconfirm",
            "reconfirmation",
            "confirmation number",
            "hotel confirmation",
            "hcn",
            "is the booking confirmed",
            "reservation is active",
        ),
        (
            "Please reconfirm the booking with the hotel",
            "Need the hotel confirmation number",
            "Please share the hotel confirmation number so the guest can check in smoothly",
            "Can you verify with the front desk that our reservation is active in their system",
            "Need HCN and reconfirmation before tomorrow's arrival",
            "Please reconfirm the stay directly with the property and share the HCN",
        ),
    ),
    "special_request": (
        "Special request",
        (
            "early check in",
            "late checkout",
            "late check out",
            "honeymoon",
            "adjoining",
            "interconnecting",
            "high floor",
            "baby crib",
            "room decoration",
            "away from the elevator",
        ),
        (
            "Request early check-in for the guests",
            "Ask for adjoining rooms for the family",
            "Couple is celebrating their honeymoon, please request room decoration and high floor",
            "Can the hotel arrange a baby crib and late checkout until 2 PM",
            "Travellers asked for interconnecting rooms away from the elevator",
            "Please add a note for non-smoking quiet room on a high floor",
        ),
    ),
    "special_assistance": (
        "Special assistance",
        (
            "wheelchair",
            "accessible",
            "assistance",
            "disabled",
            "mobility",
            "medical needs",
            "step free",
            "hearing impairment",
            "elderly passenger",
        ),
        (
            "Traveller needs a wheelchair-accessible room",
            "Arrange assistance for an elderly guest",
            "Elderly passenger requires wheelchair assistance and a ground-floor accessible bathroom",
            "Guest has limited mobility and needs step-free access to the room",
            "Traveller with hearing impairment needs accessible room support",
            "Disabled guest requires mobility assistance and ground floor room",
        ),
    ),
    "no_show": (
        "No-show",
        ("no show", "did not arrive", "missed check in", "never turned up", "marked as no show"),
        (
            "Guest could not reach the hotel, marked no-show",
            "Hotel charged no-show though we informed them",
            "Hotel marked the booking as no-show even though the guest arrived at midnight",
            "Client missed check-in due to traffic and was billed a no-show fee",
            "Guest never turned up at the property and supplier flagged no-show",
            "Property applied a no-show penalty even though the guest checked in late",
        ),
    ),
    "overbooking_relocation": (
        "Overbooking or relocation",
        (
            "overbooked",
            "oversold",
            "relocated",
            "relocate",
            "walked",
            "no room available",
            "no rooms left",
            "moved to another hotel",
            "turned away",
        ),
        (
            "Hotel is overbooked and moved the guest elsewhere",
            "Guest was relocated to another property",
            "Property says they have no rooms left and walked our client to a nearby hotel",
            "Hotel is oversold for tonight and wants to relocate the family elsewhere",
            "Guest arrived at check-in and was turned away because the hotel overbooked",
            "Supplier walked our passengers to an alternate hotel due to overbooking",
        ),
    ),
    "payment_issue": (
        "Payment issue",
        (
            "payment failed",
            "charged twice",
            "double charged",
            "debited twice",
            "duplicate charge",
            "upi payment",
            "wallet was charged twice",
            "payment",
            "debited",
        ),
        (
            "Payment was debited twice for one booking",
            "Payment failed but amount was deducted",
            "Our card was debited twice for the same reservation, please reverse the duplicate charge",
            "UPI payment went through from our bank but the booking shows payment failed",
            "Agency wallet was charged twice when we retried checkout",
            "Credit card payment failed at gateway yet funds were debited",
        ),
    ),
    "invoice_request": (
        "Invoice request",
        ("invoice", "gst", "gstin", "tax invoice", "tax bill", "credit note", "billing receipt", "bill", "receipt"),
        (
            "Send the GST invoice for this booking",
            "Need a tax invoice copy",
            "Please email the GST tax invoice with our agency GSTIN for accounting",
            "Need a copy of the final billing receipt and credit note for this stay",
            "Client's finance team needs the tax bill for reimbursement",
            "Can you send the final invoice and receipt for our records",
        ),
    ),
    "disruption_flight": (
        "Flight disruption",
        (
            "flight cancelled",
            "flight delayed",
            "flight canceled",
            "connecting flight",
            "morning flight",
            "missed connection",
            "missed their connection",
            "stranded at the airport",
            "airline",
        ),
        (
            "Their flight got cancelled so they cannot reach the hotel",
            "Flight delayed, guests will arrive late",
            "IndiGo cancelled their morning flight so the guests will miss tonight's check-in",
            "Connecting flight was delayed by 6 hours, passengers are stranded at the airport",
            "Airline rescheduled the departure and the travellers missed their connection",
            "Flight cancellation left travellers unable to make check-in today",
        ),
    ),
    "disruption_advisory": (
        "Travel advisory disruption",
        ("advisory", "travel advisory", "airspace", "closure", "curfew", "cyclone", "storm", "strike", "unrest"),
        (
            "Airspace closure means travel cannot happen",
            "Government advisory against travel to the city",
            "Regional airspace closure has grounded all flights into the destination",
            "Government issued a travel advisory due to severe cyclone and city curfew",
            "Airport workers strike and civil unrest mean clients cannot travel there",
            "Severe storm and city curfew make travel unsafe under official advisory",
        ),
    ),
    "supplier_complaint": (
        "Supplier complaint",
        (
            "complaint",
            "dirty",
            "mould",
            "broken ac",
            "rude",
            "poor service",
            "service was terrible",
            "not as described",
            "nothing like the photos",
        ),
        (
            "Guests complain the room was dirty",
            "Hotel staff were rude to our clients",
            "Guests reported the room had mould, broken AC, and dirty linens",
            "Front desk staff were extremely rude and refused to help our clients",
            "The resort was nothing like the photos and service was terrible",
            "Travellers filed a complaint about poor housekeeping and rude hotel service",
        ),
    ),
    "other": (
        "Other",
        (),
        (
            "General question about our account",
            "How do I add a new sub-agent login to our agency account",
            "Just checking what your weekend support hours are",
            "Can someone from account management call us about annual volume incentives",
        ),
    ),
}

# Specific intents that should win over broader sibling intents when their own cues fire.
_SIBLING_OVERRIDES: tuple[tuple[str, str, float], ...] = (
    ("cancellation_waiver", "cancellation", 0.18),
    ("refund_dispute", "refund_status", 0.20),
    ("refund_status", "cancellation", 0.14),
    ("refund_dispute", "cancellation", 0.14),
    ("disruption_flight", "cancellation", 0.16),
    ("disruption_advisory", "disruption_flight", 0.14),
    ("special_assistance", "special_request", 0.16),
    ("no_show", "disruption_flight", 0.10),
)

_FREE_CUT_PATTERN = re.compile(r"\b(?:cut|deduct\w*|short)\b.*\brefund\b|\brefund\b.*\b(?:cut|deduct\w*|short)\b", re.I)


class IntentSuggestion(BaseModel):
    code: str
    confidence: float
    rationale: str


class _LLMIntentItem(BaseModel):
    code: str
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str


class _LLMIntentOutput(BaseModel):
    suggestions: list[_LLMIntentItem]


_example_vectors: dict[str, list[tuple[str, list[float]]]] = {}
_example_embedder_name: str = ""
_example_locks: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()


def _loop_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _example_locks.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _example_locks[loop] = lock
    return lock


async def _examples() -> dict[str, list[tuple[str, list[float]]]]:
    global _example_embedder_name
    embedder = get_embedder()
    if _example_vectors and _example_embedder_name == embedder.name:
        return dict(_example_vectors)
    async with _loop_lock():
        embedder = get_embedder()
        if not _example_vectors or _example_embedder_name != embedder.name:
            codes_and_examples = [(code, ex) for code, (_, _, examples) in INTENTS.items() for ex in examples]
            vecs = await embedder.embed([ex for _, ex in codes_and_examples])
            built: dict[str, list[tuple[str, list[float]]]] = {code: [] for code in INTENTS}
            for (code, ex), vec in zip(codes_and_examples, vecs, strict=True):
                built[code].append((ex, vec))
            _example_vectors.clear()
            _example_vectors.update(built)
            _example_embedder_name = embedder.name
        return dict(_example_vectors)


def _matched_cues(code: str, lowered: str) -> list[str]:
    """Return non-overlapping cue matches, keeping longer/more specific phrases first."""
    raw = [c for c in INTENTS[code][1] if f" {' '.join(tokens(c))} " in lowered]
    # Preserve declared order for ties, but drop a shorter cue if it is already inside a longer matched cue.
    kept: list[str] = []
    for cue in raw:
        cue_norm = " ".join(tokens(cue))
        if any(cue != other and cue_norm in " ".join(tokens(other)) for other in raw):
            continue
        kept.append(cue)
    return kept


async def _knn_suggest(text: str, limit: int = 3) -> list[IntentSuggestion]:
    """Embedding kNN over labelled examples + phrase cues with sibling disambiguation."""
    toks = tokens(text)
    if not toks:
        return [IntentSuggestion(code="other", confidence=0.3, rationale="no clear cue in the text")]

    lowered = " " + " ".join(toks) + " "
    [query] = await get_embedder().embed([text])
    examples_by_code = await _examples()

    raw_scores: dict[str, float] = {}
    matched_cues: dict[str, list[str]] = {}
    rationales: dict[str, str] = {}

    for code, examples in examples_by_code.items():
        cues = _matched_cues(code, lowered)
        matched_cues[code] = cues
        sims = sorted(((cosine(query, vec), ex) for ex, vec in examples), key=lambda p: p[0], reverse=True)
        _, best_example = sims[0]
        top_k = [max(s, 0.0) for s, _ in sims[:_KNN_K]]
        weights = (0.60, 0.25, 0.15)[: len(top_k)]
        knn_sim = sum(w * s for w, s in zip(weights, top_k, strict=True)) / sum(weights)

        cue_score = 0.35 * min(len(cues), 2)
        if any(len(tokens(c)) >= 2 for c in cues):
            cue_score += 0.08
        score = cue_score + 0.65 * knn_sim
        if code == "refund_dispute" and not cues and _FREE_CUT_PATTERN.search(text):
            score += 0.35
            cues = ["short refund"]
            matched_cues[code] = cues

        raw_scores[code] = score
        if cues:
            rationales[code] = f"mentions {', '.join(repr(c) for c in cues[:2])}"
        else:
            rationales[code] = f"closest to the example {best_example!r}"

    # Sibling disambiguation: specific cues outweigh generic sibling cues.
    for specific, generic, boost in _SIBLING_OVERRIDES:
        if matched_cues.get(specific):
            raw_scores[specific] += boost
            if matched_cues.get(generic):
                raw_scores[generic] = max(0.0, raw_scores[generic] - boost * 0.75)

    scored = sorted(((score, code, rationales[code]) for code, score in raw_scores.items()), reverse=True)
    # Normalise over at least the top 3 qualifying intents so confidence is invariant to `limit`.
    pool = [s for s in scored if s[0] > 0.18][: max(limit, 3)]
    if not pool:
        return [IntentSuggestion(code="other", confidence=0.3, rationale="no clear cue in the text")]

    total = sum(s for s, _, _ in pool) or 1.0
    suggestions: list[IntentSuggestion] = []
    for score, code, why in pool:
        has_cue = bool(matched_cues.get(code))
        share = score / total
        strength = min(1.0, score + (0.28 if has_cue else 0.10))
        conf = round(max(0.05, min(0.95, share * strength)), 2)
        suggestions.append(IntentSuggestion(code=code, confidence=conf, rationale=why))
    suggestions.sort(key=lambda s: s.confidence, reverse=True)
    return suggestions[:limit]


async def _llm_suggest(
    text: str,
    booking_ref: str | None,
    candidates: list[IntentSuggestion],
    limit: int,
) -> list[IntentSuggestion] | None:
    """Fallback to ModelGateway (`intents.suggest`) when kNN confidence is below threshold."""
    redacted = redact(text)
    taxonomy = "\n".join(f"- {code}: {label}" for code, (label, _, _) in INTENTS.items())
    candidate_hint = ", ".join(f"{c.code} ({c.confidence:.2f})" for c in candidates)
    booking_line = f"\nBooking reference: {redact(booking_ref)}" if booking_ref else ""
    req = ModelRequest(
        purpose="intents.suggest",
        tier="fast",
        system=(
            "You classify B2B travel support messages into the frozen OpsDesk intent taxonomy. "
            f"Choose up to {limit} intents ordered by confidence (0.0 to 1.0), each with a concise one-line rationale. "
            "Use ONLY codes from the allowed taxonomy."
        ),
        messages=[
            ChatMessage(
                role="user",
                content=(
                    f"Allowed intents:\n{taxonomy}\n\n"
                    f"Initial kNN candidates: {candidate_hint}{booking_line}\n\n"
                    f"Message:\n{redacted}"
                ),
            )
        ],
        max_tokens=256,
        temperature=0.0,
    )
    try:
        out = await get_gateway().structured(req, _LLMIntentOutput)
    except (MissingFixtureError, ProblemError):
        return None

    seen: set[str] = set()
    cleaned: list[IntentSuggestion] = []
    for item in out.suggestions:
        if item.code not in INTENTS or item.code in seen:
            continue
        seen.add(item.code)
        rationale = " ".join(item.rationale.split()) or f"classified as {INTENTS[item.code][0]}"
        cleaned.append(
            IntentSuggestion(
                code=item.code,
                confidence=round(max(0.05, min(0.95, float(item.confidence))), 2),
                rationale=rationale,
            )
        )
    if not cleaned:
        return None
    cleaned.sort(key=lambda s: s.confidence, reverse=True)
    return cleaned[:limit]


async def suggest_intents(text: str, booking_ref: str | None = None, limit: int = 3) -> list[IntentSuggestion]:
    """Top intents for free text: kNN + cues first, LLM fallback (`intents.suggest`) when confidence < 0.6."""
    limit = max(1, limit)
    if not tokens(text):
        return [IntentSuggestion(code="other", confidence=0.3, rationale="no clear cue in the text")]
    knn = await _knn_suggest(text, limit=limit)
    if not knn or knn[0].code == "other" or knn[0].confidence < LLM_FALLBACK_THRESHOLD:
        llm = await _llm_suggest(text, booking_ref=booking_ref, candidates=knn, limit=limit)
        if llm:
            return llm
    return knn
