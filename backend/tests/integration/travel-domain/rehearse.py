"""Opt-in HTTP rehearsal for an isolated synthetic deployment, immediately after demo-reset.

Uses the normal demo logins, assistant, supplier portal or worker, and booking worker. Consumes the
Rao booking. Never resets a deployment or changes the configured approval threshold.
"""

import argparse
from datetime import datetime
from time import monotonic, sleep
from uuid import uuid4

import httpx

from opsdesk.iam.demo_users import USERS
from opsdesk.iam.seed import DEMO_PASSWORD

REF = "TBOH-418230"
NOTICE = "doc_si421_notice"
F1 = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it "
    "because of the airspace closure, notice attached. Please cancel their Dubai hotel without charges. "
    "Also the Kapoor refund for Phuket still hasn't come, it's been 9 days. "
    "And can you check the Singapore booking for Ms Iyer next month is reconfirmed?"
)


def login(client: httpx.Client, user: str) -> dict[str, str]:
    email = next(item.email for item in USERS if item.id == "usr_" + user)
    result = client.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD}).raise_for_status().json()
    assert result["principal"]["user_id"] == "usr_" + user
    return {"Authorization": "Bearer " + result["access_token"]}


def rehearse(client: httpx.Client, *, scripted: bool = False, manual_supplier: bool = False) -> None:
    priya, arjun, anita, esha = (login(client, user) for user in ("priya_mns", "arjun_bnr", "anita", "esha"))

    def read(path, actor=priya):
        return client.get(path, headers=actor).raise_for_status().json()

    def post(path, body=None, actor=priya):
        headers = {**actor, "Idempotency-Key": uuid4().hex}
        return client.post(path, json=body, headers=headers).raise_for_status().json()

    def wait_for(path, key, expected, actor=priya, timeout=45):
        deadline = monotonic() + timeout
        while True:
            result = read(path, actor)
            if result[key] == expected:
                return result
            if monotonic() >= deadline:
                raise TimeoutError(f"{path} expected {key}={expected}, last value {result[key]}")
            sleep(0.5)

    booking_path = "/travel/bookings/" + REF
    notice_path = "/documents/" + NOTICE
    for path in (booking_path, notice_path + "/content"):
        assert client.get(path, headers=arjun).status_code == 404
    booking = read(booking_path)
    assert booking["agency_id"] == "agy_mns" and booking["status"] == "confirmed" and not booking["open_operations"]
    assert read(notice_path)["status"] == "uploaded"
    assert read("/documents/doc_injected_voucher")["status"] == "uploaded"
    assert any(a["operation"]["booking_ref"] == "TBOH-460000" for a in read("/transactions/approvals", esha)["items"])
    day = booking["items"][0]["check_in"]
    assert read("/travel/flights/SI/421/status?date=" + day)["status"] == "cancelled"
    session = "/assist/sessions/" + post("/assist/sessions", {})["id"]
    post(session + "/messages", {"content": F1, "attachment_document_ids": [NOTICE]})
    deadline = monotonic() + 100
    while (view := read(session))["session"]["status"] != "waiting_user":
        if monotonic() >= deadline:
            raise TimeoutError(f"Assistant stopped at {view['session']['status']}")
        sleep(0.5)
    assert len(view["issues"]) == 3
    reply = " ".join(m["content"] for m in view["messages"] if m["role"] == "assistant")
    assert all(code in reply for code in ("RF-77120", "HL-55102", "Q7M4TZ", "Q7M4T2"))
    (finding,) = [f["data"] for f in view["findings"] if f["source"]["kind"] == "uploaded_document"]
    assert finding["decision"] == "disclose_and_proceed" and finding["fields"]["event_date"] == day
    (card,) = view["consent_requests"]
    assert card["state"] == "pending" and card["charge"]["amount_minor"] == 1_840_000
    notice = read(notice_path + "/analysis")
    # Scripted mode has no recordings for moving calendar dates. Its bounded
    # text parser must still extract the actual notice and match the stay.
    if scripted:
        assert notice["model"] in (None, "scripted") and notice["extraction_method"] == "text_layer"
    else:
        assert notice["model"] == "replay"
    assert notice["fields"]["event_date"]["value"] == day
    assert notice["discrepancies"] == ["pnr_match: expected Q7M4TZ, found Q7M4T2"]
    voucher = post("/documents/doc_injected_voucher/analyze", {"booking_ref": REF})
    assert voucher["suspected_instructions"] and not voucher["relevance"]["relevant"] and voucher["model"] is None
    print("F1, dated notice, PNR disclosure, injection warning and agency isolation passed.", flush=True)

    # Decline the paid proposal. Exercise the optional waiver branch through the public
    # supplier and ledger endpoints, with a fresh consent for the new quote.
    old = "/transactions/operations/" + card["operation_id"]
    post(
        session + "/consent",
        {"consent_request_id": card["id"], "quote_hash": card["quote_hash"], "decision": "declined"},
    )
    original = wait_for(old, "state", "withdrawn", timeout=20)
    assert original["booking_ref"] == REF and original["attempts"] == 0 and original["consent_id"]
    # Declining resolves the original cancellation ticket. Open a new waiver request.
    ticket = post(
        "/tickets",
        {
            "title": "Rao airspace waiver",
            "description": "SI 421 cancelled, notice attached.",
            "booking_ref": REF,
            "intent_code": "cancellation",
            "agency_id": "agy_mns",
            "requester_id": "usr_priya_mns",
            "created_via": "portal",
        },
    )["id"]

    started = monotonic()
    waiver = post(
        "/supply/waivers",
        {
            "ticket_id": ticket,
            "booking_ref": REF,
            "reason_code": "force_majeure_airspace",
            "evidence_document_ids": [NOTICE],
        },
        anita,
    )
    assert waiver["state"] == "requested"
    if manual_supplier:
        supplier = login(client, "sup_azure")
        decision = post(
            "/supplier-portal/waivers/" + waiver["id"] + "/decision",
            {"outcome": "approved", "note": "SI 421 airspace closure verified for the Rao stay."},
            supplier,
        )
        assert decision["decided_by"]["id"] == "usr_sup_azure" and decision["waiver_ref"].startswith("WV-")
    else:
        decision = wait_for("/supply/waivers/" + waiver["id"], "state", "approved", anita, 35)
    elapsed = monotonic() - started
    messages = read("/supply/side-conversations/" + waiver["side_conversation_id"] + "/messages", anita)
    delay = (datetime.fromisoformat(decision["decided_at"]) - datetime.fromisoformat(messages[0]["at"])).total_seconds()
    assert decision["state"] == "approved" and len(messages) == 2
    if manual_supplier:
        print("Azure Creek approved in the supplier portal.", flush=True)
    else:
        assert decision["waiver_ref"] == "WV-30418" and 20 <= delay < 35
        print(f"Supplier approved in {delay:.2f}s (observed after {elapsed:.2f}s).", flush=True)
    quote = post(
        "/transactions/quotes",
        {
            "operation_type": "cancel_booking",
            "booking_ref": REF,
            "params": {"waiver_id": waiver["id"]},
        },
    )
    assert quote["breakdown"]["charge"]["amount_minor"] == 0
    assert quote["breakdown"]["refund"]["amount_minor"] == 5_520_000
    assert quote["breakdown"]["waiver_applied"] == decision["waiver_ref"]
    op = post("/transactions/operations", {"quote_id": quote["id"], "ticket_id": ticket})
    path = "/transactions/operations/" + op["id"]
    post(
        path + "/consent",
        {
            "quote_hash": quote["quote_hash"],
            "decision": "approved",
            "channel": "assistant_card",
            "conditions": [{"type": "waiver_approved", "value": waiver["id"]}],
        },
    )
    pending = read(path)
    assert pending["state"] == "awaiting_approval" and pending["attempts"] == 0
    post("/transactions/approvals/" + pending["approval_id"] + "/approve", {"note": "Verified SI 421 waiver."}, esha)
    assert post(path + "/execute?expected_hash=" + quote["quote_hash"])["state"] == "submitted"
    wait_for(path, "state", "confirmed", timeout=20)
    final = post(path + "/verify")
    assert final["state"] == "verified" and final["attempts"] == 1 and final["external_ref"].startswith("CNX-")
    assert read(booking_path)["status"] == "cancelled"
    (refund,) = read("/travel/refunds?booking_ref=" + REF)
    assert refund["refund_ref"] == final["refund_ref"] and refund["status"] == "initiated"
    assert refund["amount"]["amount_minor"] == 5_520_000
    print(f"Verified {final['external_ref']}, INR 55,200 refund initiated, one submission.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo-origin", required=True, help="Dedicated synthetic deployment only, e.g. http://localhost:8000"
    )
    parser.add_argument("--scripted", action="store_true", help="Expect scripted models and dated PDF text extraction")
    parser.add_argument("--manual-supplier", action="store_true", help="Decide as the Azure Creek demo supplier")
    args = parser.parse_args()
    origin = httpx.URL(args.demo_origin)
    if not __debug__ or origin.path != "/" or origin.query or origin.fragment or origin.userinfo or not origin.host:
        parser.error("Use an origin without credentials or a path and enable assertions.")
    if origin.scheme != "https" and not (origin.scheme == "http" and origin.host in {"localhost", "127.0.0.1", "::1"}):
        parser.error("Use HTTPS for a remote demo.")
    with httpx.Client(base_url=origin.join("/api/v1/"), timeout=30) as client:
        rehearse(client, scripted=args.scripted, manual_supplier=args.manual_supplier)
