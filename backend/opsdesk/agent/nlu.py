"""Structured NLU understanding, deterministic entity extractors, and reconciliation."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, cast, get_args

from pydantic import BaseModel, Field

from opsdesk.agent.schemas import IssueEntities, OperationType
from opsdesk.agent.standins import standin_store
from opsdesk.ai.public import (
    INTENTS,
    ChatMessage,
    ModelRequest,
    RequestMetadata,
    get_gateway,
    redact,
)
from opsdesk.core.money import Money

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "nlu_parse.md"

ExplicitRequestValue = OperationType | Literal["refund_chase", "information"]

ALLOWED_EXPLICIT_REQUESTS: frozenset[str] = frozenset(
    v for part in get_args(ExplicitRequestValue) for v in get_args(part)
)

_KNOWN_CITIES: tuple[str, ...] = (
    "Dubai",
    "Phuket",
    "Singapore",
    "Goa",
    "Jaipur",
    "Mumbai",
    "Delhi",
    "Bengaluru",
    "Bangkok",
    "Bali",
    "Maldives",
    "London",
    "Paris",
    "Tokyo",
    "Abu Dhabi",
    "Doha",
    "Kuala Lumpur",
    "Udaipur",
    "Kochi",
    "Chennai",
    "Hyderabad",
    "Kolkata",
    "Shimla",
    "Manali",
    "Agra",
    "Rome",
    "Zurich",
    "Istanbul",
)

_DEVANAGARI_CITY_ALIASES: dict[str, str] = {
    "दुबई": "Dubai",
    "फुकेत": "Phuket",
    "सिंगापुर": "Singapore",
    "गोवा": "Goa",
    "मुंबई": "Mumbai",
    "दिल्ली": "Delhi",
    "जयपुर": "Jaipur",
    "बेंगलुरु": "Bengaluru",
    "बैंकॉक": "Bangkok",
    "बाली": "Bali",
    "मालदीव": "Maldives",
}

_NON_NAME_WORDS: frozenset[str] = frozenset(
    {
        "mr",
        "mrs",
        "ms",
        "miss",
        "dr",
        "the",
        "this",
        "that",
        "their",
        "our",
        "your",
        "also",
        "please",
        "pls",
        "hotel",
        "booking",
        "stay",
        "refund",
        "flight",
        "airline",
        "cancellation",
        "cancel",
        "client",
        "guest",
        "guests",
        "pax",
        "agency",
        "free",
        "full",
        "partial",
        "urgent",
        "check",
        "status",
        "special",
        "room",
        "rooms",
        "date",
        "dates",
        "name",
        "invoice",
        "gst",
        "payment",
        "next",
        "last",
        "new",
        "old",
        "same",
        "one",
        "two",
        "three",
        "night",
        "nights",
        "day",
        "days",
        "month",
        "week",
        "today",
        "tomorrow",
        "tonight",
        "dubai",
        "phuket",
        "singapore",
        "goa",
        "jaipur",
        "mumbai",
        "delhi",
        "bangkok",
        "bali",
        "maldives",
        "london",
        "paris",
        "tokyo",
        "bhai",
        "sir",
        "madam",
        "ji",
        "sahab",
        "saheb",
        "aaj",
        "kal",
        "parso",
        *(w for c in _KNOWN_CITIES for w in c.lower().split()),
        "abhi",
        "bina",
        "aur",
        "lekin",
        "kyunki",
        "mera",
        "hamara",
        "unka",
        "unko",
        "wala",
        "wali",
        "nahi",
        "kar",
        "karna",
        "kijiye",
        "rupaye",
        "hazar",
        "hazaar",
        "lakh",
    }
)

_BOOKING_REF_RE = re.compile(r"\bTBOH-\d{6}\b")
_FLIGHT_RE = re.compile(
    r"(?<![A-Z0-9-])(?:(?!RF\b|HL\b|RS\b|IN\b|AM\b|PM\b|NO\b|ID\b)[A-Z]{2}|[0-9][A-Z]|[A-Z][0-9])[\s-]?\d{2,4}\b(?!\d)"
)
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_DMY_SLASH_RE = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b")
_DAY_MONTH_RE = re.compile(
    r"\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*(?:\s+\d{4})?\b",
    re.IGNORECASE,
)
_MONTH_DAY_RE = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,?\s+\d{4})?\b",
    re.IGNORECASE,
)
_RELATIVE_DATE_RE = re.compile(
    r"\b(?:next\s+(?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r"|in\s+\d+\s+(?:days?|hours?|weeks?)"
    r"|tomorrow|tonight|today|yesterday"
    r"|agle\s+(?:mahine|hafte)|agla\s+(?:mahina|hafta)|parso|kal|aaj)\b"
    r"|(?<![\u0900-\u097F])(?:अगले\s+(?:महीने|हफ्ते)|परसों|कल|आज)(?![\u0900-\u097F])",
    re.IGNORECASE,
)
_AMOUNT_RE = re.compile(r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.\d{1,2})?)", re.IGNORECASE)
_HINGLISH_AMOUNT_RE = re.compile(
    r"\b([0-9][0-9,]*(?:\.\d{1,2})?)\s*"
    r"(rupaye|rupees?|rs\.?|inr|hazar|hazaar|lakhs?|रुपये|रुपए|हज़ार|हजार|लाख)"
    r"(?![A-Za-z0-9_\u0900-\u097F])",
    re.IGNORECASE,
)
_HONORIFIC_NAME_RE = re.compile(
    r"\b(?:Mr\.?\s*(?:&|and)\s*Mrs\.?|Mr\.?|Mrs\.?|Ms\.?|Miss|Dr\.?)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
)
_HINGLISH_HONORIFIC_RE = re.compile(r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?)\s+(?:[Jj]i|[Ss]ahab|[Ss]aheb)\b")
_POSSESSIVE_NAME_RE = re.compile(
    r"\b(?:the\s+)?([A-Z][a-z]{2,})\s+(?:family|refund|booking|stay|hotel|cancellation|ka|ke|ki)\b"
)
_FOR_NAME_RE = re.compile(r"\bfor\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b")
# Titles and "family" a live model keeps around a name ("Mr & Mrs Rao", "the Kapoor family"); the booking
# search matches bare names.
_NAME_TITLES_RE = re.compile(
    r"^(?:the\s+)?(?:(?:Mrs|Mr|Ms|Miss|Dr|Shri|Smt)\b\.?\s*(?:(?:&|and)\s+)?)*|(?:'s|\s+family)$", re.IGNORECASE
)


class NluEntities(BaseModel):
    booking_refs: list[str] = Field(default_factory=list)
    traveller_names: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)
    amounts: list[str] = Field(default_factory=list)
    flights: list[str] = Field(default_factory=list)


class NluIssue(BaseModel):
    summary: str
    intent_code: str
    explicit_request: str | None = None
    entities: NluEntities = Field(default_factory=NluEntities)
    missing: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)


class NluParseOutput(BaseModel):
    issues: list[NluIssue] = Field(default_factory=list)


class ReconciledIssue(BaseModel):
    summary: str
    intent_code: str
    explicit_request: ExplicitRequestValue | None = None
    entities: IssueEntities = Field(default_factory=IssueEntities)
    cities: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)


class ReconciledNlu(BaseModel):
    issues: list[ReconciledIssue] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


@lru_cache
def load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8").strip()


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        clean = item.strip()
        if not clean:
            continue
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            out.append(clean)
    return out


# ---------------------------------------------------------------- deterministic extractors


def extract_booking_refs(text: str) -> list[str]:
    return list(dict.fromkeys(_BOOKING_REF_RE.findall(text)))


def extract_flights(text: str) -> list[str]:
    return _dedupe([m.group(0).strip() for m in _FLIGHT_RE.finditer(text)])


def extract_dates(text: str) -> list[str]:
    matches: list[tuple[int, str]] = []
    for regex in (_ISO_DATE_RE, _DMY_SLASH_RE, _DAY_MONTH_RE, _MONTH_DAY_RE, _RELATIVE_DATE_RE):
        for m in regex.finditer(text):
            matches.append((m.start(), m.group(0).strip()))
    matches.sort(key=lambda pair: pair[0])
    return _dedupe([val for _, val in matches])


def _parse_amount_to_money(num_text: str) -> Money | None:
    cleaned = num_text.replace(",", "").strip()
    if not cleaned:
        return None
    if "." in cleaned:
        whole_str, frac_str = cleaned.split(".", 1)
        if not whole_str.isdigit() or not frac_str.isdigit():
            return None
        paise = int(frac_str.ljust(2, "0")[:2])
        return Money(amount_minor=int(whole_str) * 100 + paise)
    if not cleaned.isdigit():
        return None
    return Money(amount_minor=int(cleaned) * 100)


def extract_amounts(text: str) -> list[Money]:
    out: list[Money] = []
    seen: set[int] = set()
    hinglish_matches = list(_HINGLISH_AMOUNT_RE.finditer(text))
    hinglish_spans = [m.span() for m in hinglish_matches]
    for m in _AMOUNT_RE.finditer(text):
        start, end = m.span()
        # Skip base amount matches subsumed by a Hinglish unit multiplier (e.g. "₹2" in "₹2 lakh").
        if any(start < hs_end and end > hs_start for hs_start, hs_end in hinglish_spans):
            continue
        money = _parse_amount_to_money(m.group(1))
        if money is not None and money.amount_minor not in seen:
            seen.add(money.amount_minor)
            out.append(money)
    for m in hinglish_matches:
        base = _parse_amount_to_money(m.group(1))
        if base is None:
            continue
        unit = m.group(2).lower()
        if unit in ("hazar", "hazaar", "हज़ार", "हजार"):
            money = Money(amount_minor=base.amount_minor * 1_000)
        elif unit in ("lakh", "lakhs", "लाख"):
            money = Money(amount_minor=base.amount_minor * 100_000)
        else:
            money = base
        if money.amount_minor not in seen:
            seen.add(money.amount_minor)
            out.append(money)
    return out


def extract_traveller_names(text: str) -> list[str]:
    found: list[tuple[int, str]] = []
    for m in _HONORIFIC_NAME_RE.finditer(text):
        candidate = m.group(1).strip()
        if candidate.lower() not in _NON_NAME_WORDS:
            found.append((m.start(), candidate))
    for m in _HINGLISH_HONORIFIC_RE.finditer(text):
        candidate = m.group(1).strip()
        parts = candidate.split()
        if all(p.lower() not in _NON_NAME_WORDS for p in parts):
            found.append((m.start(), candidate))
    for m in _POSSESSIVE_NAME_RE.finditer(text):
        candidate = m.group(1).strip()
        if candidate.lower() not in _NON_NAME_WORDS:
            found.append((m.start(), candidate))
    for m in _FOR_NAME_RE.finditer(text):
        candidate = m.group(1).strip()
        parts = candidate.split()
        if all(p.lower() not in _NON_NAME_WORDS for p in parts):
            found.append((m.start(), candidate))
    found.sort(key=lambda pair: pair[0])
    return _dedupe([name for _, name in found])


def extract_cities(text: str, extra_cities: list[str] | None = None) -> list[str]:
    known: list[str] = list(_KNOWN_CITIES)
    # shortcut: city names come from every agency's stand-in bookings (matched, never shown); switch to
    # travel's city list when M3 publishes one.
    for b in standin_store().bookings.values():
        if b.city not in known:
            known.append(b.city)
    if extra_cities:
        for c in extra_cities:
            if c not in known:
                known.append(c)

    found: list[tuple[int, str]] = []
    for city in known:
        m = re.search(rf"\b{re.escape(city)}\b", text, re.IGNORECASE)
        if m:
            found.append((m.start(), city))
    for devanagari, canonical in _DEVANAGARI_CITY_ALIASES.items():
        dm = re.search(rf"(?<![\u0900-\u097F]){re.escape(devanagari)}(?![\u0900-\u097F])", text)
        if dm:
            found.append((dm.start(), canonical))
    found.sort(key=lambda pair: pair[0])
    return _dedupe([city for _, city in found])


# ---------------------------------------------------------------- request builders


def build_request(
    text: str,
    *,
    run_id: str | None = None,
    step_id: str | None = None,
    agency_id: str | None = None,
) -> ModelRequest:
    """Build the redacted ModelRequest passed to `ModelGateway.structured(..., NluParseOutput)`."""
    return ModelRequest(
        purpose="nlu.parse",
        tier="fast",
        system=load_prompt(),
        messages=[ChatMessage(role="user", content=redact(text))],
        metadata=RequestMetadata(
            run_id=run_id,
            step_id=step_id,
            agency_id=agency_id,
            module="agent",
        ),
    )


def build_structured_request(
    text: str,
    *,
    run_id: str | None = None,
    step_id: str | None = None,
    agency_id: str | None = None,
) -> ModelRequest:
    """Build the exact post-schema-suffix ModelRequest that `ModelGateway.structured` hashes."""
    req = build_request(text, run_id=run_id, step_id=step_id, agency_id=agency_id)
    system = (
        f"{req.system}\n\nReply with one JSON object only, matching this JSON Schema:\n"
        f"{json.dumps(NluParseOutput.model_json_schema(), sort_keys=True)}"
    ).strip()
    return req.model_copy(update={"system": system})


# ---------------------------------------------------------------- reconciliation


def _amount_matches_text(raw_amount: str, det_amounts: list[Money], text: str) -> bool:
    if raw_amount.strip() and raw_amount.strip() in text:
        return True
    parsed = extract_amounts(raw_amount)
    if not parsed:
        # Also handle bare numeric strings like "18400" if the model dropped the currency symbol.
        plain = _parse_amount_to_money(raw_amount)
        if plain is not None:
            parsed = [plain]
    det_minor = {m.amount_minor for m in det_amounts}
    return any(m.amount_minor in det_minor for m in parsed)


def _mentioned(value: str, text: str) -> bool:
    """Every word of the value appears in the text (case-insensitive), or matches a Devanagari city alias."""
    lowered = text.lower()
    if all(re.search(rf"\b{re.escape(word)}\b", lowered) for word in value.lower().split()):
        return True
    lowered_val = value.lower()
    return any(
        canon.lower() == lowered_val
        and re.search(rf"(?<![\u0900-\u097F]){re.escape(dev)}(?![\u0900-\u097F])", text) is not None
        for dev, canon in _DEVANAGARI_CITY_ALIASES.items()
    )


_ROOM_DETAIL_RE = re.compile(r"\b(?:room|upgrade|category|bed)\b", re.IGNORECASE)
_NAME_DETAIL_RE = re.compile(r"\b(?:name|spelling|spelt|spelled)\b", re.IGNORECASE)
_BOOKING_REF_DETAIL_RE = re.compile(r"\bbooking\s+(?:ref|reference|number|id)\b", re.IGNORECASE)


def _missing_codes(intent_code: str, missing: list[str]) -> list[str]:
    """The agent asks about missing details by code; a live model describes them in words."""
    codes: list[str] = []
    for item in _dedupe(missing):
        if intent_code == "amendment_room" and _ROOM_DETAIL_RE.search(item):
            item = "target_room_type"
        elif intent_code == "amendment_name" and _NAME_DETAIL_RE.search(item):
            item = "corrected_name"
        elif _BOOKING_REF_DETAIL_RE.search(item):
            item = "booking_ref"
        if item not in codes:
            codes.append(item)
    return codes


def reconcile(text: str, raw: NluParseOutput) -> ReconciledNlu:
    """Reconcile structured model output against deterministic extractors and frozen taxonomies."""
    det_refs = extract_booking_refs(text)
    det_refs_set = set(det_refs)
    det_amounts = extract_amounts(text)
    det_flights = extract_flights(text)
    det_dates = extract_dates(text)
    det_names = extract_traveller_names(text)
    det_cities = extract_cities(text)

    notes: list[str] = []
    reconciled: list[ReconciledIssue] = []

    for item in raw.issues:
        intent_code = item.intent_code.strip()
        if intent_code not in INTENTS:
            notes.append(f"mapped unknown intent {intent_code!r} to 'other'")
            intent_code = "other"

        explicit_req: ExplicitRequestValue | None = None
        if item.explicit_request is not None:
            cleaned_req = item.explicit_request.strip()
            if cleaned_req in ALLOWED_EXPLICIT_REQUESTS:
                explicit_req = cast(ExplicitRequestValue, cleaned_req)
            elif cleaned_req:
                notes.append(f"cleared unknown explicit_request {cleaned_req!r}")

        kept_refs: list[str] = []
        for ref in _dedupe(item.entities.booking_refs):
            if ref in det_refs_set:
                kept_refs.append(ref)
            else:
                notes.append(f"dropped invented ref {ref}")

        kept_amounts: list[str] = []
        for amt in _dedupe(item.entities.amounts):
            if _amount_matches_text(amt, det_amounts, text):
                kept_amounts.append(amt)
            else:
                notes.append(f"dropped invented amount {amt}")

        # Names and cities drive the booking search, so an invented one could pick the wrong booking.
        cities: list[str] = []
        names: list[str] = []
        for kind, values, kept in (
            ("city", item.entities.cities, cities),
            ("name", [_NAME_TITLES_RE.sub("", v).strip() for v in item.entities.traveller_names], names),
        ):
            for value in _dedupe(values):
                if _mentioned(value, text):
                    kept.append(value)
                else:
                    notes.append(f"dropped invented {kind} {value}")
        # Only known city names search bookings; anything else (an airport code like DXB) gives way to the
        # cities the text and this issue's own summary both name.
        known_cities = _dedupe([c for value in cities for c in extract_cities(value)])
        if known_cities != cities:
            notes.extend(f"dropped non-city {value}" for value in cities if not extract_cities(value))
            cities = known_cities or [c for c in extract_cities(item.summary) if c in det_cities]
        dates = _dedupe(item.entities.dates)
        flights = _dedupe(item.entities.flights)

        reconciled.append(
            ReconciledIssue(
                summary=item.summary.strip() or "Agency request",
                intent_code=intent_code,
                explicit_request=explicit_req,
                entities=IssueEntities(
                    booking_refs=kept_refs,
                    traveller_names=names,
                    dates=dates,
                    amounts=kept_amounts,
                    flights=flights,
                ),
                cities=cities,
                missing=_missing_codes(intent_code, item.missing),
                ambiguities=_dedupe(item.ambiguities),
            )
        )

    # Single-issue enrichment: backfill deterministic names/cities/flights/dates if model omitted them.
    if len(reconciled) == 1:
        only = reconciled[0]
        if not only.entities.traveller_names and det_names:
            only.entities.traveller_names = list(det_names)
        if not only.cities and det_cities:
            only.cities = list(det_cities)
        if not only.entities.flights and det_flights:
            only.entities.flights = list(det_flights)
        if not only.entities.dates and det_dates:
            only.entities.dates = list(det_dates)

    # Add any booking refs present in the text that the model missed.
    present_refs = {r for iss in reconciled for r in iss.entities.booking_refs}
    missed_refs = [r for r in det_refs if r not in present_refs]
    for ref in missed_refs:
        target: ReconciledIssue | None = None
        for iss in reconciled:
            if ref in iss.summary:
                target = iss
                break
        if target is None and len(reconciled) == 1:
            target = reconciled[0]
        elif target is None:
            # Attach to the first issue that has no booking ref yet if unambiguous.
            without_ref = [iss for iss in reconciled if not iss.entities.booking_refs]
            if len(without_ref) == 1:
                target = without_ref[0]

        if target is not None:
            target.entities.booking_refs.append(ref)
        else:
            reconciled.append(
                ReconciledIssue(
                    summary=f"Request regarding {ref}",
                    intent_code="other",
                    explicit_request=None,
                    entities=IssueEntities(booking_refs=[ref]),
                )
            )
        notes.append(f"added missed ref {ref}")

    # A waiver asked for on a booking that is also being cancelled is part of that cancellation: the cancel
    # flow already weighs waivers, and a second issue would quote and ask twice.
    cancels = [i for i in reconciled if i.explicit_request in ("cancel_booking", "cancel_item")]
    for waiver in [i for i in reconciled if i.intent_code == "cancellation_waiver"]:
        refs = set(waiver.entities.booking_refs)
        # Same booking by ref; with no ref, only when the message is just this cancellation and this waiver.
        same = [c for c in cancels if refs & set(c.entities.booking_refs)] if refs else cancels
        if same and (refs or len(reconciled) == 2):
            reconciled.remove(waiver)
            notes.append(f"folded waiver request into cancellation of {', '.join(sorted(refs)) or 'the booking'}")

    return ReconciledNlu(issues=reconciled, notes=notes)


async def parse(
    text: str,
    *,
    run_id: str | None = None,
    step_id: str | None = None,
    agency_id: str | None = None,
) -> ReconciledNlu:
    """Call `nlu.parse` through ModelGateway with redaction, then reconcile against extractors."""
    req = build_request(text, run_id=run_id, step_id=step_id, agency_id=agency_id)
    raw = await get_gateway().structured(req, NluParseOutput)
    return reconcile(text, raw)


def to_debug_dict(result: ReconciledNlu) -> dict[str, Any]:
    return result.model_dump()
