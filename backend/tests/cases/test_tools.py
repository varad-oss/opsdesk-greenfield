"""Agent tools of cases, sla and iam (contract §11.2)."""

from typing import Any

import pytest

from opsdesk.cases import service
from opsdesk.cases.tools import TOOLS as CASES
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.pagination import PageParams
from opsdesk.core.tenancy import Principal
from opsdesk.core.testing import DEMO_PRINCIPALS, tool_context
from opsdesk.core.tools import ToolResult
from opsdesk.iam.tools import TOOLS as IAM
from opsdesk.sla.tools import TOOLS as SLA

SPECS = {spec.name: spec for spec in [*CASES, *SLA, *IAM]}
ASSISTANT = DEMO_PRINCIPALS["priya_mns"].as_ai_agent()
OTHER_ASSISTANT = DEMO_PRINCIPALS["arjun_bnr"].as_ai_agent()
TICKET = {"title": "Cancel Dubai", "description": "Flight cancelled", "intent_code": "cancellation_waiver",
          "booking_ref": "TBOH-418230"}  # fmt: skip


pytestmark = pytest.mark.usefixtures("demo_world")


async def call(name: str, principal: Principal = ASSISTANT, key: str = "k", **data: Any) -> ToolResult[Any]:
    spec = SPECS[name]
    return await spec.handler(tool_context(principal, key), spec.input_model.model_validate(data))


async def timeline_length(ticket_id: str) -> int:
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        page = await service.timeline(ticket_id, PageParams(limit=200))
    return len(page.items)


def test_the_catalog_is_complete() -> None:
    assert set(SPECS) == {
        "cases.find_tickets", "cases.get_ticket", "cases.get_linked_tickets", "cases.create_ticket",
        "cases.update_ticket", "cases.add_message", "cases.escalate_ticket", "cases.route_ticket",
        "sla.get_ticket_sla", "iam.get_my_agency",
    }  # fmt: skip
    assert {spec.owner for spec in SPECS.values()} == {"M2"}


async def test_the_assistant_creates_one_ticket_per_key() -> None:
    first = await call("cases.create_ticket", **TICKET, case_group_id="ses_demo01")
    again = await call("cases.create_ticket", **TICKET, case_group_id="ses_demo01")
    assert first.ok
    assert first.data.id == again.data.id
    ticket = first.data
    assert (ticket.agency_id, ticket.requester_id, ticket.created_via) == ("agy_mns", "usr_priya_mns", "assistant")
    assert (ticket.created_by.type, ticket.created_by.on_behalf_of) == ("ai_agent", "usr_priya_mns")


async def test_tickets_from_one_message_are_grouped() -> None:
    ids = []
    for n, booking in enumerate(("TBOH-418230", "TBOH-421664")):
        created = await call(
            "cases.create_ticket", key=str(n), **TICKET | {"booking_ref": booking}, case_group_id="ses_x01"
        )
        ids.append(created.data.id)
    linked = await call("cases.get_linked_tickets", ticket_id=ids[0])
    assert (ids[1], "case_group") in [(item.ticket.id, item.link.reason) for item in linked.data.items]


@pytest.mark.parametrize(
    ("tool", "data"),
    [
        ("cases.get_ticket", {}),
        ("cases.get_linked_tickets", {}),
        ("cases.update_ticket", {"priority": "p1"}),
        ("cases.add_message", {"kind": "public", "body": "hi"}),
        ("cases.escalate_ticket", {"reason": "x"}),
        ("cases.route_ticket", {}),
        ("sla.get_ticket_sla", {}),
    ],
)
async def test_another_agency_gets_not_found(tool: str, data: dict[str, Any]) -> None:
    mine = (await call("cases.create_ticket", **TICKET)).data
    result = await call(tool, OTHER_ASSISTANT, ticket_id=mine.id, **data)
    assert not result.ok
    assert result.error is not None
    assert result.error.code == "not_found"


async def test_find_returns_only_the_callers_agency() -> None:
    result = await call("cases.find_tickets", OTHER_ASSISTANT)
    assert {t.agency_id for t in result.data.items} == {"agy_bnr"}
    result = await call("cases.find_tickets", booking_ref="TBOH-415907", intent_code="refund_status")
    assert [t.ticket_number for t in result.data.items] == ["OD-10988"]


async def test_the_assistant_can_hand_off_but_the_agency_user_cannot() -> None:
    for tool, data in (("cases.escalate_ticket", {"reason": "Low confidence"}), ("cases.route_ticket", {})):
        ticket = (await call("cases.create_ticket", key=tool, **TICKET)).data
        person = await call(tool, DEMO_PRINCIPALS["priya_mns"], ticket_id=ticket.id, **data)
        assert person.error is not None
        assert person.error.code == "forbidden"
        assert (await call(tool, ticket_id=ticket.id, **data)).ok


async def test_every_write_tool_acts_once_per_key() -> None:
    ticket = (await call("cases.create_ticket", **TICKET)).data
    for tool, data in (
        ("cases.add_message", {"kind": "internal", "body": "note"}),
        ("cases.update_ticket", {"status": "open", "tags": ["vip"]}),
        ("cases.route_ticket", {"hints": {"skill": "waivers"}}),
        ("cases.escalate_ticket", {"reason": "Supplier silent"}),
    ):
        first = await call(tool, key=tool, ticket_id=ticket.id, **data)
        entries = await timeline_length(ticket.id)
        again = await call(tool, key=tool, ticket_id=ticket.id, **data)
        assert first.ok, first.error
        assert again.data == first.data
        assert await timeline_length(ticket.id) == entries, tool


async def test_sla_tool_returns_the_ticket_sla() -> None:
    result = await call("sla.get_ticket_sla", DEMO_PRINCIPALS["anita"], ticket_id="tkt_11002")
    assert (result.data.due_reason, result.data.state) == ("lcd", "at_risk")


async def test_suppliers_have_no_case_tools() -> None:
    result = await call("cases.find_tickets", DEMO_PRINCIPALS["sup_azure"])
    assert result.error is not None
    assert result.error.code == "forbidden"


async def test_unexpected_errors_are_not_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr("opsdesk.cases.service.get_ticket", broken)
    with pytest.raises(RuntimeError):
        await call("cases.get_ticket", ticket_id="tkt_11002")
    assert ProblemError("not_found").code == "not_found"
