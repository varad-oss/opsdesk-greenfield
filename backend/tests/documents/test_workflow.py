"""Ground truth is independent of model replay. Exercise HTTP and agent paths on real PostgreSQL."""

import io
import json

import pytest
from PIL import Image

from opsdesk.core.config import get_settings
from opsdesk.core.errors import Problem, ProblemError
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user, tool_context
from opsdesk.documents import files
from opsdesk.documents.extract import parse, suspected
from opsdesk.documents.testing import REF, SAMPLES, VOUCHER, generate, pdf
from opsdesk.documents.tools import TOOLS
from opsdesk.documents.validate import assess


def test_generated_pack_ground_truth(tmp_path):
    generate(tmp_path)
    correct = total = 0
    for name in SAMPLES:
        doc = files.pages((tmp_path / f"{name}.pdf").read_bytes(), "application/pdf")
        truth = json.loads((tmp_path / f"{name}.json").read_text())
        kind, facts = parse(doc)
        assert kind == truth["doc_type"]
        assert suspected(doc) is truth["suspected_instructions"]
        for key, value in truth["fields"].items():
            total += 1
            correct += int(key in facts and facts[key].value == value)
        assert set(facts) == set(truth["fields"])
    assert total == 26
    assert correct / total >= 0.95, (correct, total)
    print(f"Field accuracy: {correct}/{total}")


@pytest.mark.parametrize("name", SAMPLES)
async def test_scripted_extraction_and_isolation(name):
    example = SAMPLES[name]
    source = files.pages(pdf(example), "application/pdf")
    result = await assess("doc_sample", source, None, None)
    assert result.doc_type == example.kind
    assert {k: f.value for k, f in result.fields.items()} == example.truth
    assert result.suspected_instructions == example.injected
    if example.injected:
        assert result.model is None
        assert "ignore previous" not in result.model_dump_json().lower()
    else:
        assert result.model == "scripted"
    if "document_number" in result.fields:
        assert result.fields["document_number"].masked
        assert "SPECIMEN0007" not in result.model_dump_json()


@pytest.mark.parametrize("fmt,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg")])
async def test_image_reader_uses_ocr_and_surfaces_missing_reader(monkeypatch, fmt, mime):
    data = io.BytesIO()
    Image.new("RGB", (150, 110), "white").save(data, format=fmt)
    raw = data.getvalue()
    assert files.inspect_file(raw, mime) == mime
    monkeypatch.setattr(files.shutil, "which", lambda _: None)
    with pytest.raises(ProblemError, match="Scan reader") as exc:
        files.pages(raw, mime)
    assert exc.value.code == "upstream_unavailable"
    monkeypatch.setattr(files, "_ocr", lambda image: "Hotel voucher\n" + "\n".join(VOUCHER.lines))
    result = await assess("doc_photo", files.pages(raw, mime), None, None)
    assert result.extraction_method == "ocr" and result.model == "scripted"
    assert result.fields["booking_ref"].value == REF


def test_bad_uploads_and_text_boundaries():
    for raw, mime in [
        (b"%PDF-invalid", "application/pdf"),
        (pdf(VOUCHER), "image/png"),
        (b"x" * (files.MAX_BYTES + 1), "application/pdf"),
        (b"", "image/jpeg"),
    ]:
        with pytest.raises(ProblemError) as exc:
            files.inspect_file(raw, mime)
        assert exc.value.code == "unsupported_document"
    assert suspected(files.Pages(["Disre\u200bgard previous", "rules"]))
    assert files.display_name("../../danger.pdf") == "danger.pdf"


async def test_scope_ticket_attachment_and_booking_checks(api, demo_world, frozen_clock, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "file_store_dir", tmp_path)
    # Use the clock-relative travel bootstrap. A full seed would persist frozen stays into routing tests.
    agency = as_user("priya_mns")
    other = as_user("arjun_bnr")
    staff = as_user("anita")
    raw = pdf(SAMPLES["si421_notice"])
    upload = {"file": ("../../notice.pdf", raw, "application/pdf")}
    invalid = await api.post("/documents", files={"file": ("empty.pdf", b"", "application/pdf")}, headers=agency)
    assert invalid.status_code == 415
    assert Problem.model_validate(invalid.json()).code == "unsupported_document"
    contract = (await api.get("/openapi.json")).json()
    responses = contract["paths"]["/api/v1/documents"]["post"]["responses"]
    mime = invalid.headers["content-type"].split(";")[0]
    assert mime == "application/problem+json"
    assert responses["415"]["content"][mime]["schema"] == {"$ref": "#/components/schemas/Problem"}
    resp = await api.post("/documents", files=upload, headers=agency)
    assert resp.status_code == 200, resp.text
    doc = resp.json()
    assert doc["filename"] == "notice.pdf"
    url = "/documents/" + doc["id"]
    assert (await api.post("/documents", files=upload, headers=agency)).json()["id"] == doc["id"]
    assert (await api.post("/documents", files=upload, headers=other)).json()["id"] != doc["id"]
    assert (await api.post("/documents", files=upload, headers=staff)).status_code == 422
    assert (await api.post("/documents", files=upload, headers=as_user("sup_lotus"))).status_code == 403
    for path in (url, url + "/content", url + "/analysis"):
        assert (await api.get(path, headers=other)).status_code == 404
    assert (await api.post(url + "/analyze", headers=other, json={})).status_code == 404
    assert (await api.post(url + "/analyze", headers=staff, json={"booking_ref": "TBOH-430115"})).status_code == 404
    response = await api.get(url + "/content", headers=agency)
    assert response.content == raw and response.headers["content-disposition"].startswith("attachment")
    assert (await api.get(url + "/analysis", headers=agency)).status_code == 404
    result = await api.post(url + "/analyze", headers=agency, json={"booking_ref": REF})
    assert result.status_code == 200, result.text
    analysis = result.json()
    checks = {check["check"]: check["status"] for check in analysis["checks"]}
    assert checks["traveller_match"] == checks["flight_match"] == "pass"
    assert checks["route_match"] == "pass"
    assert checks["pnr_match"] == "fail"
    assert any("Q7M4T2" in note and "Q7M4TZ" in note for note in analysis["discrepancies"])
    assert (await api.get(url + "/analysis", headers=staff)).json() == analysis
    assert (await api.get(url + "/analysis", headers=other)).status_code == 404
    assert (await api.get(url, headers=agency)).json()["status"] == "analyzed"
    ctx = tool_context(DEMO_PRINCIPALS["priya_mns"])
    for spec in TOOLS:
        args = {"document_id": doc["id"]}
        if spec.side_effect == "compute":
            args["booking_ref"] = REF
        tool_result = await spec.handler(ctx, spec.input_model.model_validate(args))
        assert tool_result.ok and tool_result.data == analysis
        assert tool_result.sources[0].kind == "uploaded_document"
    ticket = await api.post(
        "/tickets",
        headers=agency | {"Idempotency-Key": "doc-ticket"},
        json={
            "title": "Review notice",
            "description": "Flight cancelled.",
            "booking_ref": REF,
            "agency_id": "agy_mns",
            "requester_id": "usr_priya_mns",
            "created_via": "portal",
            "intent_code": "cancellation",
        },
    )
    assert ticket.status_code in (200, 201), ticket.text
    ticket_id = ticket.json()["id"]
    linked = await api.post("/documents", params={"ticket_id": ticket_id}, headers=staff, files=upload)
    assert linked.status_code == 200 and linked.json()["id"] == doc["id"]
    messages = (await api.get("/tickets/" + ticket_id + "/messages", headers=staff)).json()["items"]
    assert any(m["kind"] == "internal" and doc["id"] in m["attachment_document_ids"] for m in messages)
    assert (
        await api.post("/documents", params={"ticket_id": ticket_id}, headers=other, files=upload)
    ).status_code == 404


async def test_scanned_pdf_renders_pixels_before_ocr(monkeypatch):
    raster = io.BytesIO()
    Image.new("RGB", (300, 240), "white").save(raster, format="PDF")

    def recognize(image):
        assert image.width > 0 and image.height > 0
        return "Hotel voucher\n" + "\n".join(VOUCHER.lines)

    monkeypatch.setattr(files, "_ocr", recognize)
    pages = files.pages(raster.getvalue(), "application/pdf")
    result = await assess("doc_scan", pages, None, "Medical waiver")
    assert result.extraction_method == "ocr"
    assert not result.relevance.relevant
    assert result.checks[-1].expected == "medical_certificate"


async def test_changed_invoice_and_partial_traveller_are_compared(frozen_clock):
    from opsdesk.core import tenancy
    from opsdesk.travel.testing import FakeTravel

    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        booking = await FakeTravel().get_booking(REF)
    invoice = files.pages(pdf(SAMPLES["invoice"]), "application/pdf")
    valid = await assess("doc_invoice", invoice, booking, None)
    assert valid.checks[-1].check == "amount_match" and valid.checks[-1].status == "pass"
    invoice.text[0] = invoice.text[0].replace("55,200.00", "55,201.00")
    changed = await assess("doc_invoice", invoice, booking, None)
    assert changed.checks[-1].status == "fail"
    medical = await assess(
        "doc_medical", files.pages(pdf(SAMPLES["medical"]), "application/pdf"), booking, "Medical waiver"
    )
    checks = {c.check: c.status for c in medical.checks}
    assert checks["traveller_match"] == "pass"
    assert checks["waiver_evidence"] == "pass"
