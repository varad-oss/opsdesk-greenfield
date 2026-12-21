"""Consumers can replay scoped ledger and supplier reads without a database."""

import pytest

from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.core.types import ActorRef, SourceRef
from opsdesk.supply.public import ReconfirmResult, WaiverRequest
from opsdesk.supply.testing import FakeSupply
from opsdesk.transactions import rules
from opsdesk.transactions.public import Operation
from opsdesk.transactions.schemas import QuoteInput
from opsdesk.transactions.testing import FakeTransactions
from opsdesk.travel.testing import FakeTravel


async def test_ledger_snapshots_are_filtered_and_detached(frozen_clock):
    priya = DEMO_PRINCIPALS["priya_mns"]
    with tenancy.use(priya):
        booking = await FakeTravel().get_booking("TBOH-418230")
        quote = rules.price(
            QuoteInput(operation_type="cancel_booking", booking_ref=booking.booking_ref), booking, "qte_demo"
        )
        op = Operation(
            id="opn_demo",
            ticket_id="tkt_demo",
            agency_id=booking.agency_id,
            type=quote.operation_type,
            booking_ref=booking.booking_ref,
            state="awaiting_consent",
            quote=quote,
            created_by=ActorRef.from_principal(priya),
        )
        ledger = FakeTransactions(op)
        assert await ledger.list_operations(booking.booking_ref, op.ticket_id, op.state) == [op]
        assert not await ledger.list_operations(state="approved")
        (await ledger.get(op.id)).state = "withdrawn"
        assert await ledger.get(op.id) == op
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]):
        assert await ledger.list_operations() == []
        with pytest.raises(ProblemError, match="not_found"):
            await ledger.get(op.id)
    with tenancy.use(DEMO_PRINCIPALS["sup_azure"]):
        with pytest.raises(ProblemError, match="forbidden"):
            await ledger.list_operations()


async def test_supplier_snapshots_require_service_access(frozen_clock):
    request = WaiverRequest(
        id="wvr_demo",
        booking_ref="TBOH-418230",
        item_ids=["item_1"],
        reason_code="force_majeure_airspace",
        evidence_document_ids=["doc_si421_notice"],
        side_conversation_id="sdc_demo",
        state="requested",
    )
    confirmation = ReconfirmResult(
        status="confirmed",
        hotel_confirmation_no="HL-55102",
        source=SourceRef(kind="supplier_system", ref="TBOH-421664", label="Hotel", as_of=frozen_clock),
    )
    supply = FakeSupply("agy_mns", waivers=(request,), confirmations={"TBOH-421664": confirmation})
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        assert await supply.reconfirm("TBOH-421664") == confirmation
        (await supply.get_waiver(request.id)).state = "approved"
    with tenancy.use(tenancy.system_principal("agy_mns")):
        assert await supply.get_waiver(request.id) == request
    with tenancy.use(tenancy.system_principal("agy_bnr")):
        with pytest.raises(ProblemError, match="not_found"):
            await supply.get_waiver(request.id)
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        with pytest.raises(ProblemError, match="forbidden"):
            await supply.reconfirm("TBOH-421664")
