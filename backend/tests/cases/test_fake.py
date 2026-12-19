"""FakeCases must behave like the real module, or tests in other workstreams prove nothing."""

from typing import Any

import pytest

from opsdesk.cases import public
from opsdesk.cases.public import CreateTicket, TicketFilters
from opsdesk.cases.testing import FakeCases
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.testing import DEMO_PRINCIPALS


async def story(cases: Any) -> list[Any]:
    """One ticket's life through the facade, without ids and times."""
    seen: list[Any] = []
    new = CreateTicket(agency_id="agy_mns", requester_id="usr_priya_mns", title="Cancel", description="Please",
                       intent_code="refund_status", booking_ref="TBOH-415907", created_via="portal")  # fmt: skip
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        ticket = await cases.create_ticket(new)
        seen += [ticket.status, ticket.priority, ticket.region, ticket.queue, ticket.linked_count, ticket.sla.state]
        seen += [t.ticket_number for t in await cases.find_tickets(TicketFilters(q="kapoor"))]
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        seen.append((await cases.add_message(ticket.id, "internal", "note")).kind)
        after = await cases.assign(ticket.id, "usr_anita")
        seen += [after.status, after.assignee_id, after.queue]
        seen.append((await cases.append_timeline(ticket.id, "operation.state_changed", "Confirmed")).type)
        seen.append((await cases.escalate(ticket.id, "Silent")).state)
        escalated = await cases.get_ticket(ticket.id)
        seen += [escalated.queue, escalated.assignee_id]
        for call in (cases.set_status(ticket.id, "closed"), cases.get_ticket("tkt_missing")):
            with pytest.raises(ProblemError) as caught:
                await call
            seen.append(caught.value.code)
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]), pytest.raises(ProblemError) as caught:
        await cases.append_timeline(ticket.id, "x.y", "z")
    seen.append(caught.value.code)
    return seen


async def test_the_fake_tells_the_same_story_as_the_real_module(demo_world: None) -> None:
    assert await story(FakeCases()) == await story(public)
