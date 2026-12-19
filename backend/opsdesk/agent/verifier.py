"""Claim verifier: checks every money amount, percentage, date, and reference in an outgoing reply.

Every extracted claim must map to data already present in the run's principal-scoped CaseFile
(tool outputs, quotes, operations, findings, tickets, bookings, or the user's own messages).
The verifier never reads stand-in stores directly, so another agency's data can never pass.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.schemas import LedgerQuote
from opsdesk.agent.standins import BookingSnapshot

_MONEY_RE = re.compile(r"(?:₹\s*|INR\s*|Rs\.?\s*)(\d[\d,]*(?:\.\d{1,2})?)", re.IGNORECASE)
_PERCENT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_MONTH_PAT = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
_DMY_DATE_RE = re.compile(rf"\b(\d{{1,2}})\s+({_MONTH_PAT})\.?,?\s+(\d{{4}})\b", re.IGNORECASE)
_MDY_DATE_RE = re.compile(rf"\b({_MONTH_PAT})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})\b", re.IGNORECASE)

_REF_RE = re.compile(r"\b(?:TBOH-\d{6}|RF-\d+|HL-\d+|CXL-\d+|AMD-\d+|WV-\d+|OD-\d+|CONF-\d+|PAY-\d+)\b", re.IGNORECASE)
_PNR_PREFIX_RE = re.compile(r"\bPNR[:#\s]+([A-Z0-9]{5,8})\b")
_STANDALONE_PNR_RE = re.compile(
    r"(?<![A-Za-z0-9-])(?=[A-Z0-9]{6}(?![A-Za-z0-9-]))(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]{6}"
)


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    unsupported: tuple[str, ...] = ()
    checked_counts: dict[str, int] = field(default_factory=dict)


def parse_money_to_paise(raw: str) -> int | None:
    """Parse a currency string such as '₹18,400', 'Rs 500', 'INR 18,400.00', or '18,400' to integer paise."""
    m = _MONEY_RE.search(raw)
    num_str = m.group(1) if m else raw.strip()
    cleaned = num_str.replace(",", "").strip()
    if not cleaned:
        return None
    try:
        return int((Decimal(cleaned) * 100).quantize(Decimal("1")))
    except (InvalidOperation, ValueError):
        return None


def _norm_percent(raw_num: str) -> str:
    try:
        val = Decimal(raw_num).normalize()
        # Avoid scientific notation like 1E+2 for 100
        text = format(val, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return f"{text}%"
    except (InvalidOperation, ValueError):
        return f"{raw_num}%"


def _safe_iso_date(year: int, month: int, day: int) -> str | None:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def extract_money(text: str) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []
    for match in _MONEY_RE.finditer(text):
        paise = parse_money_to_paise(match.group(1))
        if paise is not None:
            out.append((match.group(0).strip(), paise))
    return out


def extract_percentages(text: str) -> list[tuple[str, str]]:
    return [(match.group(0).strip(), _norm_percent(match.group(1))) for match in _PERCENT_RE.finditer(text)]


def extract_dates(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for match in _ISO_DATE_RE.finditer(text):
        iso = _safe_iso_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        if iso is not None:
            out.append((match.group(0), iso))
    for match in _DMY_DATE_RE.finditer(text):
        month = _MONTH_MAP.get(match.group(2).lower()[:4]) or _MONTH_MAP.get(match.group(2).lower()[:3])
        if month is not None:
            iso = _safe_iso_date(int(match.group(3)), month, int(match.group(1)))
            if iso is not None:
                out.append((match.group(0), iso))
    for match in _MDY_DATE_RE.finditer(text):
        month = _MONTH_MAP.get(match.group(1).lower()[:4]) or _MONTH_MAP.get(match.group(1).lower()[:3])
        if month is not None:
            iso = _safe_iso_date(int(match.group(3)), month, int(match.group(2)))
            if iso is not None:
                out.append((match.group(0), iso))
    return out


def extract_refs(text: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for match in _REF_RE.finditer(text):
        tok = match.group(0).upper()
        if tok not in seen:
            seen.add(tok)
            found.append(tok)
    for match in _PNR_PREFIX_RE.finditer(text):
        tok = match.group(1)
        if tok not in seen:
            seen.add(tok)
            found.append(tok)
    for match in _STANDALONE_PNR_RE.finditer(text):
        tok = match.group(0)
        if tok not in seen:
            seen.add(tok)
            found.append(tok)
    return found


@dataclass
class _EvidenceBag:
    paise: set[int] = field(default_factory=set)
    percents: set[str] = field(default_factory=set)
    dates: set[str] = field(default_factory=set)
    refs: set[str] = field(default_factory=set)

    def add_text(self, text: str | None) -> None:
        if not text:
            return
        for _, p in extract_money(text):
            self.paise.add(p)
        for _, pct in extract_percentages(text):
            self.percents.add(pct)
        for _, iso in extract_dates(text):
            self.dates.add(iso)
        for ref in extract_refs(text):
            self.refs.add(ref)

    def add_date(self, val: date | datetime | str | None) -> None:
        if val is None:
            return
        if isinstance(val, datetime):
            self.dates.add(val.date().isoformat())
        elif isinstance(val, date):
            self.dates.add(val.isoformat())
        elif isinstance(val, str):
            self.add_text(val)

    def add_quote(self, quote: LedgerQuote | None) -> None:
        if quote is None:
            return
        b = quote.breakdown
        self.paise.add(b.charge.amount_minor)
        self.paise.add(b.refund.amount_minor)
        self.paise.add(b.fees.amount_minor)
        if b.waiver_applied:
            self.add_text(b.waiver_applied)
        self.add_text(quote.policy_tier_label)
        self.add_text(quote.conditions_text)
        self.add_date(quote.valid_until)
        self.add_mapping(quote.params)

    def add_booking(self, booking: BookingSnapshot) -> None:
        self.refs.add(booking.ref)
        self.paise.add(booking.paid.amount_minor)
        self.add_date(booking.check_in)
        self.add_text(booking.note)
        self.add_text(booking.hotel)
        self.add_text(booking.city)
        for tier in booking.policy:
            self.paise.add(tier.charge.amount_minor)
            self.add_text(tier.label)

    def add_mapping(self, obj: Any) -> None:
        if obj is None:
            return
        if isinstance(obj, dict):
            if "amount_minor" in obj and isinstance(obj["amount_minor"], int):
                self.paise.add(obj["amount_minor"])
            for v in obj.values():
                self.add_mapping(v)
        elif isinstance(obj, (list, tuple, set)):
            for item in obj:
                self.add_mapping(item)
        elif isinstance(obj, (date, datetime)):
            self.add_date(obj)
        elif isinstance(obj, str):
            self.add_text(obj)


def _collect_evidence(state: CaseFile) -> _EvidenceBag:
    bag = _EvidenceBag()

    for op in state.operations:
        bag.refs.add(op.booking_ref)
        if op.external_ref:
            bag.refs.add(op.external_ref)
        if op.refund_ref:
            bag.refs.add(op.refund_ref)
        bag.add_quote(op.quote)

    bag.add_quote(state.prior_quote)
    if state.pending_waiver_ref:
        bag.add_text(state.pending_waiver_ref)
    if state.waiver_conditions_text:
        bag.add_text(state.waiver_conditions_text)
    if state.external_event_payload:
        bag.add_mapping(state.external_event_payload)

    for cr in state.consent_requests:
        bag.paise.add(cr.charge.amount_minor)
        bag.add_text(cr.summary_text)
        for cond in cr.conditions_offered:
            if isinstance(cond.value, str):
                bag.add_text(cond.value)
            elif cond.value is not None:
                bag.paise.add(cond.value.amount_minor)

    for booking in state.bookings.values():
        bag.add_booking(booking)

    for candidates in state.candidates_by_issue.values():
        for booking in candidates:
            bag.add_booking(booking)

    for policy in state.policies.values():
        bag.refs.add(policy.booking_ref)
        bag.add_date(policy.lcd)
        bag.paise.add(policy.current_tier.charge.amount_minor)
        bag.add_text(policy.current_tier.label)
        for tier in policy.tiers:
            bag.paise.add(tier.charge.amount_minor)
            bag.add_text(tier.label)

    for finding in state.findings:
        bag.add_text(finding.claim)
        bag.add_mapping(finding.data)
        if finding.source.ref:
            bag.add_text(finding.source.ref)
        bag.add_text(finding.source.label)

    for options in state.options_by_issue.values():
        for opt in options:
            if opt.charge is not None:
                bag.paise.add(opt.charge.amount_minor)
            bag.add_text(opt.title)
            bag.add_text(opt.explanation)
            for constraint in opt.constraints:
                bag.add_text(constraint)

    bag.add_mapping(state.refund_results)
    bag.add_mapping(state.reconfirm_results)
    bag.add_mapping(state.policy_rules)

    for ctx in state.context.values():
        bag.add_mapping(ctx.prior_tickets)
        bag.add_mapping(ctx.open_operations)
        bag.add_mapping(ctx.side_conversations)

    for brief in state.handoffs:
        for b_ref in brief.bookings:
            bag.refs.add(b_ref)
        bag.add_text(brief.current_state)
        for step_txt in brief.recommended_next_steps:
            bag.add_text(step_txt)
        for calc in brief.calculations:
            if isinstance(calc.value, str):
                bag.add_text(calc.value)
            else:
                bag.paise.add(calc.value.amount_minor)
            bag.add_text(calc.basis)
        for ev in brief.evidence:
            bag.add_text(ev.ref)
            bag.add_text(ev.label)

    for step in state.steps:
        for src in step.sources:
            if src.ref:
                bag.add_text(src.ref)
            bag.add_text(src.label)

    # User messages and NLU entities may supply lookup references (e.g. 'Booking TBOH-999999 not found'),
    # but NEVER authorize unverified money amounts, percentages, or dates in assistant replies.
    for issue in state.issues:
        for ref in issue.entities.booking_refs:
            bag.refs.add(ref)
        for ref in issue.entities.references:
            bag.refs.add(ref)

    for msg in state.messages:
        if msg.role == "user":
            for ref in extract_refs(msg.content):
                bag.refs.add(ref)

    return bag


def verify(state: CaseFile, text: str) -> VerificationResult:
    """Verify every money amount, percentage, date, and reference in `text` against `state`."""
    bag = _collect_evidence(state)
    unsupported: list[str] = []

    def _flag(token: str) -> None:
        if token not in unsupported:
            unsupported.append(token)

    money_claims = extract_money(text)
    for raw_tok, paise in money_claims:
        if paise not in bag.paise:
            _flag(raw_tok)

    percent_claims = extract_percentages(text)
    for raw_tok, norm_pct in percent_claims:
        if norm_pct not in bag.percents:
            _flag(raw_tok)

    date_claims = extract_dates(text)
    for raw_tok, iso_date in date_claims:
        if iso_date not in bag.dates:
            _flag(raw_tok)

    ref_claims = extract_refs(text)
    for ref in ref_claims:
        if ref not in bag.refs:
            _flag(ref)

    return VerificationResult(
        ok=not unsupported,
        unsupported=tuple(unsupported),
        checked_counts={
            "money": len(money_claims),
            "percentages": len(percent_claims),
            "dates": len(date_claims),
            "refs": len(ref_claims),
        },
    )
