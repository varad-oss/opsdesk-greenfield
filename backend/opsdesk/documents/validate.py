"""Compare uploaded evidence with authoritative records without declaring a document genuine."""

import re
import unicodedata
from datetime import date

from rapidfuzz.fuzz import ratio

from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import SourceRef
from opsdesk.documents.extract import REQUIRED, extract, suspected
from opsdesk.documents.files import Pages
from opsdesk.documents.schemas import DocumentAnalysis, Relevance, Signal, ValidationCheck
from opsdesk.travel.public import BookingSnapshot


def _name(name: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", name.casefold()) if ch.isalpha())


def _names_match(expected: list[str], found: str) -> bool:
    remaining = [_name(n) for n in found.split(",")]
    for name in expected:
        if not remaining:
            return False
        best = max(remaining, key=lambda n: ratio(_name(name), n))
        if not best or ratio(_name(name), best) < 90:
            return False
        remaining.remove(best)
    return not remaining


async def assess(document_id: str, pages: Pages, booking: BookingSnapshot | None, hint: str | None) -> DocumentAnalysis:
    kind, confidence, fields, model = await extract(pages)
    checks: list[ValidationCheck] = []
    signals: list[Signal] = []
    flagged = suspected(pages)
    at = now()
    uploaded = SourceRef(kind="uploaded_document", ref=document_id, label="Uploaded evidence", as_of=at)
    missing = [key for key in REQUIRED[kind] if key not in fields]
    checks.append(
        ValidationCheck(
            check="evidence_fields",
            status="warn" if missing else "pass" if REQUIRED[kind] else "unknown",
            expected=", ".join(REQUIRED[kind]) or None,
            found=", ".join(fields) or None,
            source=uploaded,
        )
    )

    def fact(key: str) -> str:
        return str(fields[key].value) if key in fields else ""

    if booking:
        source = SourceRef(kind="booking_system", ref=booking.booking_ref, label="Booking and agency notes", as_of=at)

        def compare(key: str, field: str, expected: str | None, matches: bool | None = None) -> None:
            value = fact(field)
            ok = matches if matches is not None else value == expected
            checks.append(
                ValidationCheck(
                    check=key,
                    expected=expected,
                    found=value or None,
                    source=source,
                    status="unknown" if not value or not expected else "pass" if ok else "fail",
                )
            )

        if "travellers" in fields or "travellers" in REQUIRED[kind]:
            names = [t.full_name for t in booking.travellers]
            single = kind in ("medical_certificate", "passport_bio_page", "visa_letter", "e_ticket")
            matches = (
                any(_names_match([name], fact("travellers")) for name in names)
                if single and "," not in fact("travellers")
                else _names_match(names, fact("travellers"))
            )
            compare("traveller_match", "travellers", ", ".join(names), matches)
        if "booking_ref" in fields or "booking_ref" in REQUIRED[kind]:
            compare("booking_match", "booking_ref", booking.booking_ref)
        if kind in ("airline_cancellation_notice", "e_ticket"):
            notes = (booking.agency_notes or "").upper()
            flight = re.search(r"\b([A-Z0-9]{2})\s*(\d{1,4})\b", notes)
            pnr = re.search(r"\bPNR[:\s]+([A-Z0-9]{6})\b", notes)
            if kind == "airline_cancellation_notice" or fact("route"):
                route = re.search(r"\b[A-Z]{3}-[A-Z]{3}\b", notes)
                compare("route_match", "route", route[0] if route else None)
            compare("flight_match", "flight", " ".join(flight.groups()) if flight else None)
            compare("pnr_match", "pnr", pnr[1] if pnr else None)
        stay = next((item for item in booking.items if item.hotel), None)
        if stay and stay.check_in and stay.check_out:
            if kind == "hotel_voucher":
                compare("date_match", "check_in", str(stay.check_in))
                compare("check_out_match", "check_out", str(stay.check_out))
            elif fact("event_date") and kind in ("airline_cancellation_notice", "e_ticket", "medical_certificate"):
                day = fact("event_date")
                compare(
                    "date_match",
                    "event_date",
                    f"{stay.check_in} to {stay.check_out}",
                    str(stay.check_in) <= day <= str(stay.check_out),
                )
        if kind == "invoice":
            major, minor = divmod(booking.paid.amount_minor, 100)
            compare(
                "amount_match",
                "amount_inr",
                f"{major}.{minor:02}",
                fact("amount_inr") in ({str(major), f"{major}.00"} if not minor else {f"{major}.{minor:02}"}),
            )

    if pages.has_producer:
        signals.append(Signal(signal="pdf_producer", severity="info", detail="PDF includes producer metadata."))
    if pages.created and fact("event_date"):
        try:
            if pages.created > date.fromisoformat(fact("event_date")):
                signals.append(Signal(signal="creation_date", severity="warn", detail="PDF created after event date."))
        except ValueError:
            signals.append(Signal(signal="invalid_date", severity="warn", detail="Invalid calendar date."))
    if pages.scanned or any("\ufffd" in page for page in pages.text):
        signals.append(
            Signal(signal="text_layer", severity="warn", detail="Check scanned or unreadable text manually.")
        )
    if flagged:
        signals.append(
            Signal(
                signal="suspected_instructions",
                severity="warn",
                detail="Instruction-like text detected. Review this evidence manually.",
            )
        )
    failures = [f"{c.check}: expected {c.expected}, found {c.found}" for c in checks if c.status == "fail"]
    if missing:
        failures.append("Missing fields: " + ", ".join(missing))
    issue = (hint or "").lower()
    required = None
    if re.search(r"\b(medical|illness|hospital)\b", issue):
        required = "medical_certificate"
    elif re.search(r"\b(airspace|flight cancellation|cancelled flight)\b", issue):
        required = "airline_cancellation_notice"
    if required:
        checks.append(
            ValidationCheck(
                check="waiver_evidence",
                expected=required,
                found=kind,
                status="pass" if kind == required and not missing else "warn",
                source=SourceRef(kind="policy_kb", ref="kbd_waivers", label="Supplier waiver requests", as_of=at),
            )
        )
        if kind != required:
            failures.append("Waiver evidence needed: " + required.replace("_", " "))
    relevant = (
        not flagged
        and not missing
        and kind != "other"
        and required in (None, kind)
        and not any(c.status == "fail" and c.check in ("booking_match", "traveller_match") for c in checks)
    )
    return DocumentAnalysis(
        id=new_id("dan"),
        document_id=document_id,
        doc_type=kind,
        doc_type_confidence=confidence,
        relevance=Relevance(
            issue_hint=hint,
            relevant=relevant,
            reason="Recognized travel evidence." if relevant else "Review the evidence and booking match manually.",
        ),
        fields=fields,
        checks=checks,
        discrepancies=failures,
        authenticity_signals=signals,
        suspected_instructions=flagged,
        extraction_method="ocr" if pages.scanned else "text_layer",
        model=model,
        created_at=at,
    )
