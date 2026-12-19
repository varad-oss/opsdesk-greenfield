"""Tests for M1-10: parallel read-only investigators, caps, authority ranks, and conflict resolution."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import investigators, persistence
from opsdesk.agent.casefile import CaseFile, PlanStep, PrincipalSnapshot
from opsdesk.agent.investigators import (
    AUTHORITY_RANK,
    INVESTIGATOR_TIMEOUT_S,
    INVESTIGATORS,
    MAX_TOOL_CALLS_PER_INVESTIGATOR,
    authority_rank,
    detect_and_link_conflicts,
)
from opsdesk.agent.nodes import NodeHooks, investigate
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import AgentRun, AgentSession, CaseIssue, Finding, IssueEntities
from opsdesk.agent.standins import (
    BookingSnapshot,
    ReconfirmBookingOutput,
    standin_store,
    tools_for_runtime,
)
from opsdesk.agent.testing import store
from opsdesk.ai.public import clear_failed_purposes
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.core.types import SourceRef

FLAGSHIP_MSG = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket "
    "still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is "
    "reconfirmed?"
)


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


@pytest.fixture(autouse=True)
async def _clean_state(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    clear_failed_purposes()
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    clear_failed_purposes()
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


def _hooks() -> NodeHooks:
    return NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda payload: payload)


def _wrap_slow(spec: ToolSpec, delay_s: float) -> ToolSpec:
    original = spec.handler

    async def delayed(ctx: ToolContext, data: Any) -> Any:
        await asyncio.sleep(delay_s)
        return await original(ctx, data)

    return ToolSpec(
        name=spec.name,
        description=spec.description,
        input_model=spec.input_model,
        output_model=spec.output_model,
        side_effect=spec.side_effect,
        requires_consent=spec.requires_consent,
        allowed_roles=spec.allowed_roles,
        idempotent=spec.idempotent,
        model_visible=spec.model_visible,
        timeout_s=spec.timeout_s,
        source_kind=spec.source_kind,
        owner=spec.owner,
        handler=delayed,
    )


def _make_state(
    *,
    session_id: str = "ses_inv_unit",
    run_id: str = "run_inv_unit",
    user: str = "priya_mns",
    plan: list[PlanStep] | None = None,
    issues: list[CaseIssue] | None = None,
    booking_ref_by_issue: dict[str, str] | None = None,
    bookings: dict[str, BookingSnapshot] | None = None,
    findings: list[Finding] | None = None,
) -> CaseFile:
    principal = DEMO_PRINCIPALS[user]
    default_issues = issues or [
        CaseIssue(
            id="iss_1",
            session_id=session_id,
            ordinal=1,
            summary="Cancel Rao Dubai hotel",
            intent_code="cancellation",
            explicit_request="cancel_booking",
            entities=IssueEntities(booking_refs=["TBOH-418230"]),
            status="investigating",
        )
    ]
    return CaseFile(
        session_id=session_id,
        run_id=run_id,
        principal=PrincipalSnapshot.from_principal(principal),
        issues=default_issues,
        bookings=bookings or {},
        booking_ref_by_issue=booking_ref_by_issue if booking_ref_by_issue is not None else {"iss_1": "TBOH-418230"},
        plan=plan or [],
        findings=findings or [],
    )


# ---------------------------------------------------------------- 1. Parallel execution & overlapping timestamps


async def test_parallel_investigators_overlap_step_timestamps(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del api
    base_tools = dict(tools_for_runtime())
    slow_tools = dict(base_tools)
    for name in ("travel.get_cancellation_policy", "supply.list_side_conversations", "travel.get_flight_status"):
        slow_tools[name] = _wrap_slow(base_tools[name], 0.14)
    monkeypatch.setattr(investigate, "tools_for_runtime", lambda: slow_tools)

    state = _make_state(
        session_id="ses_par_overlap",
        run_id="run_par_overlap",
        plan=[
            PlanStep(
                id="pst_1",
                step_key="get_policy",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="travel.get_cancellation_policy",
                args={"booking_ref": "TBOH-418230"},
            ),
            PlanStep(
                id="pst_2",
                step_key="list_sc",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="supply.list_side_conversations",
                args={"booking_ref": "TBOH-418230"},
            ),
            PlanStep(
                id="pst_3",
                step_key="flight_si421",
                issue_id="iss_1",
                playbook_id="travel_conditions",
                playbook_version="v1",
                tool="travel.get_flight_status",
                args={"carrier": "SI", "number": "421"},
                investigator="travel_conditions",
            ),
        ],
    )

    started = time.perf_counter()
    out = await investigate.run(state, _hooks())
    elapsed = time.perf_counter() - started

    assert all(s.status == "done" for s in out.plan)
    # Sequential would be >= 0.42s; parallel finishes close to a single 0.14s sleep.
    assert elapsed < 0.36, f"Expected parallel speedup, took {elapsed:.3f}s"

    tool_steps = [s for s in out.steps if s.stage == "investigate" and s.kind == "tool"]
    assert len(tool_steps) == 3

    # Verify overlapping [at, at + latency_ms] intervals in the trace.
    intervals = [(s.at, s.at + timedelta(milliseconds=s.latency_ms)) for s in tool_steps]
    overlaps = 0
    for i, (s1, e1) in enumerate(intervals):
        for s2, e2 in intervals[i + 1 :]:
            if s1 < e2 and s2 < e1:
                overlaps += 1
    assert overlaps >= 2, f"Expected overlapping step intervals, got {intervals}"


# ---------------------------------------------------------------- 2. Tool-call cap (<= 5 calls per investigator)


async def test_investigator_enforces_five_tool_call_cap_across_waves(api: httpx.AsyncClient) -> None:
    del api
    assert MAX_TOOL_CALLS_PER_INVESTIGATOR == 5

    # Wave 1: 3 steps for booking_policy. Wave 2 (depends on wave 1): 4 more steps for booking_policy.
    # Total queued = 7 -> 5 must execute, 2 must be skipped, and a guardrail step must be recorded.
    steps = [
        PlanStep(
            id=f"pst_w1_{i}",
            step_key=f"rule_w1_{i}",
            issue_id="iss_1",
            playbook_id="cancellation",
            playbook_version="1.0.0",
            tool="knowledge.get_policy_rule",
            args={"code": "waiver.force_majeure.airspace"},
            investigator="booking_policy",
        )
        for i in range(3)
    ] + [
        PlanStep(
            id=f"pst_w2_{i}",
            step_key=f"rule_w2_{i}",
            issue_id="iss_1",
            playbook_id="cancellation",
            playbook_version="1.0.0",
            tool="knowledge.get_policy_rule",
            args={"code": "refund.sla.days"},
            investigator="booking_policy",
            depends_on=["pst_w1_0"],
        )
        for i in range(4)
    ]
    state = _make_state(session_id="ses_cap", run_id="run_cap", plan=steps)

    out = await investigate.run(state, _hooks())
    done_steps = [s for s in out.plan if s.status == "done"]
    skipped_steps = [s for s in out.plan if s.status == "skipped"]
    assert len(done_steps) == 5
    assert len(skipped_steps) == 2
    assert all("5-tool-call cap" in (s.reason or "") for s in skipped_steps)

    cap_guardrails = [s for s in out.steps if s.kind == "guardrail" and s.name == "investigator.booking_policy.cap"]
    assert len(cap_guardrails) == 1
    assert cap_guardrails[0].status == "skipped"


# ---------------------------------------------------------------- 3. Time-budget cap (<= 20 s) & sibling isolation


async def test_investigator_timeout_records_guardrail_without_aborting_siblings(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del api
    assert INVESTIGATOR_TIMEOUT_S == 20.0
    monkeypatch.setattr(investigators, "INVESTIGATOR_TIMEOUT_S", 0.12)

    base_tools = dict(tools_for_runtime())
    custom_tools = dict(base_tools)
    custom_tools["supply.list_side_conversations"] = _wrap_slow(base_tools["supply.list_side_conversations"], 0.45)
    custom_tools["travel.get_cancellation_policy"] = _wrap_slow(base_tools["travel.get_cancellation_policy"], 0.01)
    monkeypatch.setattr(investigate, "tools_for_runtime", lambda: custom_tools)

    state = _make_state(
        session_id="ses_timeout",
        run_id="run_timeout",
        plan=[
            PlanStep(
                id="pst_slow_sup",
                step_key="list_sc",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="supply.list_side_conversations",
                args={"booking_ref": "TBOH-418230"},
                investigator="supplier",
                optional=True,
            ),
            PlanStep(
                id="pst_fast_bp",
                step_key="get_policy",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="travel.get_cancellation_policy",
                args={"booking_ref": "TBOH-418230"},
                investigator="booking_policy",
            ),
        ],
    )

    out = await investigate.run(state, _hooks())
    by_id = {s.id: s for s in out.plan}
    assert by_id["pst_slow_sup"].status == "failed"
    assert "time budget" in (by_id["pst_slow_sup"].reason or "")
    assert by_id["pst_fast_bp"].status == "done"
    assert "TBOH-418230" in out.policies

    timeout_steps = [s for s in out.steps if s.kind == "guardrail" and s.name == "investigator.supplier.timeout"]
    assert len(timeout_steps) == 1
    assert timeout_steps[0].status == "error"


# ---------------------------------------------------------------- 4. Narrow read-only toolset enforcement


async def test_investigator_refuses_out_of_toolset_and_mutating_tools(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del api
    called: list[str] = []
    base_tools = dict(tools_for_runtime())

    # Wrap a write/transact tool to prove its handler is never called.
    exec_spec = base_tools["transactions.execute_operation"]

    async def spy_handler(ctx: ToolContext, data: Any) -> Any:
        called.append(exec_spec.name)
        return await exec_spec.handler(ctx, data)

    custom_tools = dict(base_tools)
    custom_tools["transactions.execute_operation"] = ToolSpec(
        name=exec_spec.name,
        description=exec_spec.description,
        input_model=exec_spec.input_model,
        output_model=exec_spec.output_model,
        side_effect=exec_spec.side_effect,
        requires_consent=exec_spec.requires_consent,
        allowed_roles=exec_spec.allowed_roles,
        idempotent=exec_spec.idempotent,
        model_visible=exec_spec.model_visible,
        source_kind=exec_spec.source_kind,
        owner=exec_spec.owner,
        handler=spy_handler,
    )
    # Also test a tool name that IS in booking_policy's allowlist but mutated to side_effect="write".
    kb_spec = base_tools["knowledge.search"]
    custom_tools["knowledge.search"] = ToolSpec(
        name=kb_spec.name,
        description=kb_spec.description,
        input_model=kb_spec.input_model,
        output_model=kb_spec.output_model,
        side_effect="write",
        allowed_roles=kb_spec.allowed_roles,
        idempotent=kb_spec.idempotent,
        model_visible=kb_spec.model_visible,
        source_kind=kb_spec.source_kind,
        owner=kb_spec.owner,
        handler=kb_spec.handler,
    )
    monkeypatch.setattr(investigate, "tools_for_runtime", lambda: custom_tools)

    state = _make_state(
        session_id="ses_refuse",
        run_id="run_refuse",
        plan=[
            PlanStep(
                id="pst_wrong_specialist",
                step_key="wrong_tool",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="travel.get_payments",
                args={"booking_ref": "TBOH-418230"},
                investigator="supplier",
                optional=True,
            ),
            PlanStep(
                id="pst_transact",
                step_key="mutating_tool",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="transactions.execute_operation",
                args={"operation_id": "opn_1", "quote_hash": "abc12345"},
                investigator="booking_policy",
                optional=True,
            ),
            PlanStep(
                id="pst_non_readonly",
                step_key="non_readonly_tool",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="knowledge.search",
                args={"query": "waiver"},
                investigator="booking_policy",
                optional=True,
            ),
        ],
    )

    out = await investigate.run(state, _hooks())
    assert called == []
    assert all(s.status == "failed" for s in out.plan)

    guardrails = [s for s in out.steps if s.kind == "guardrail" and s.status == "error"]
    names = {s.name for s in guardrails}
    assert "investigator.supplier.toolset" in names
    assert "investigator.booking_policy.toolset" in names
    assert "investigator.booking_policy.readonly" in names


# ---------------------------------------------------------------- 5. Authority ranks & F1 travel_conditions


def test_authority_ranks_match_contract_section_11_3() -> None:
    expected = {
        "opsdesk_ledger": 1,
        "booking_system": 2,
        "supplier_system": 3,
        "flight_status": 4,
        "official_advisory": 5,
        "policy_kb": 6,
        "case_history": 7,
        "uploaded_document": 8,
        "agency_statement": 9,
        "web": 10,
    }
    assert AUTHORITY_RANK == expected
    for kind, rank in expected.items():
        assert authority_rank(kind) == rank
    assert set(INVESTIGATORS.keys()) == {"booking_policy", "supplier", "travel_conditions", "finance"}


async def test_f1_findings_carry_valid_sources_and_contract_authority_ranks(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG},
        headers=_h("priya_mns", "inv-f1-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    findings = view["findings"]
    assert len(findings) >= 5

    for fnd in findings:
        src = fnd["source"]
        assert src["kind"] in AUTHORITY_RANK
        assert src["ref"]
        assert src["label"]
        assert src["as_of"]
        assert fnd["authority_rank"] == AUTHORITY_RANK[src["kind"]]

    kinds = {fnd["source"]["kind"] for fnd in findings}
    assert {"booking_system", "supplier_system", "flight_status", "official_advisory", "policy_kb"} <= kinds

    # Verify flight status (rank 4) and official advisory (rank 5) were gathered for F1.
    flight_findings = [f for f in findings if f["source"]["kind"] == "flight_status"]
    assert any("SI 421" in f["claim"] and "cancelled" in f["claim"].lower() for f in flight_findings)
    adv_findings = [f for f in findings if f["source"]["kind"] == "official_advisory"]
    assert any("airspace" in f["claim"].lower() for f in adv_findings)

    detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    tool_names = {s["name"] for s in detail["steps"] if s["stage"] == "investigate" and s["kind"] == "tool"}
    assert {"travel.get_flight_status", "travel.get_advisories"} <= tool_names


# ---------------------------------------------------------------- 6. Conflict detection & persistence


async def test_conflict_between_booking_and_supplier_links_findings_and_persists_to_api(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Create a real session + run in Postgres so we can verify HTTP API persistence end-to-end.
    principal = DEMO_PRINCIPALS["priya_mns"]
    sid = "ses_conflict_e2e"
    run_id = "run_conflict_e2e"
    await persistence.create_session_row(
        principal,
        AgentSession(
            id=sid,
            agency_id=principal.agency_id or "agy_mns",
            user_id=principal.user_id or "usr_priya",
            status="active",
            created_at=now(),
        ),
    )
    await persistence.upsert_run(
        principal,
        AgentRun(
            id=run_id,
            session_id=sid,
            trigger="user_message",
            status="running",
            stage="investigate",
            started_at=now(),
        ),
    )
    issue = CaseIssue(
        id="iss_conflict_1",
        session_id=sid,
        ordinal=1,
        summary="Reconfirm Iyer Singapore booking",
        intent_code="reconfirmation",
        explicit_request="information",
        entities=IssueEntities(booking_refs=["TBOH-421664"]),
        status="investigating",
    )
    await persistence.upsert_issue(principal, issue)

    # Override supply.reconfirm_booking so supplier reports "pending" while booking_system reports "confirmed".
    base_tools = dict(tools_for_runtime())
    reconf_spec = base_tools["supply.reconfirm_booking"]

    async def conflicting_reconfirm(ctx: ToolContext, data: Any) -> ToolOutput[ReconfirmBookingOutput]:
        out = ReconfirmBookingOutput(
            booking_ref=data.booking_ref,
            status="pending",
            hotel_confirmation_no=None,
            supplier_id="sup_harbourlight",
            hotel="Harbourlight Hotel",
        )
        return ToolOutput(
            data=out,
            summary=f"Supplier reports {data.booking_ref} pending confirmation",
            sources=[
                SourceRef(
                    kind="supplier_system",
                    ref=data.booking_ref,
                    label=f"Supplier status for {data.booking_ref} (pending)",
                    as_of=ctx.now,
                )
            ],
        )

    custom_tools = dict(base_tools)
    custom_tools["supply.reconfirm_booking"] = ToolSpec(
        name=reconf_spec.name,
        description=reconf_spec.description,
        input_model=reconf_spec.input_model,
        output_model=reconf_spec.output_model,
        side_effect=reconf_spec.side_effect,
        allowed_roles=reconf_spec.allowed_roles,
        idempotent=reconf_spec.idempotent,
        model_visible=reconf_spec.model_visible,
        source_kind=reconf_spec.source_kind,
        owner=reconf_spec.owner,
        handler=guarded(reconf_spec.allowed_roles, conflicting_reconfirm),
    )
    monkeypatch.setattr(investigate, "tools_for_runtime", lambda: custom_tools)

    state = _make_state(
        session_id=sid,
        run_id=run_id,
        issues=[issue],
        booking_ref_by_issue={"iss_conflict_1": "TBOH-421664"},
        plan=[
            PlanStep(
                id="pst_get_bk",
                step_key="get_booking",
                issue_id="iss_conflict_1",
                playbook_id="reconfirmation",
                playbook_version="1.0.0",
                tool="travel.get_booking",
                args={"booking_ref": "TBOH-421664"},
                investigator="booking_policy",
            ),
            PlanStep(
                id="pst_reconf",
                step_key="reconfirm_booking",
                issue_id="iss_conflict_1",
                playbook_id="reconfirmation",
                playbook_version="1.0.0",
                tool="supply.reconfirm_booking",
                args={"booking_ref": "TBOH-421664"},
                investigator="supplier",
            ),
        ],
    )

    out = await investigate.run(state, _hooks())
    assert len(out.conflicts) == 1
    conflict = out.conflicts[0]
    assert conflict["winning_source_kind"] == "booking_system"
    assert conflict["winning_authority_rank"] == 2
    assert conflict["conflicting_source_kind"] == "supplier_system"
    assert conflict["conflicting_authority_rank"] == 3

    # Verify symmetric conflicts_with in memory.
    f_booking = next(f for f in out.findings if f.source.kind == "booking_system")
    f_supplier = next(f for f in out.findings if f.source.kind == "supplier_system")
    assert f_booking.conflicts_with == [f_supplier.id]
    assert f_supplier.conflicts_with == [f_booking.id]

    # Verify decision step recorded what differed.
    decisions = [s for s in out.steps if s.kind == "decision" and s.name == "conflict_resolution"]
    assert len(decisions) == 1
    assert "booking_system" in decisions[0].summary
    assert "supplier_system" in decisions[0].summary
    assert "confirmed" in decisions[0].summary and "pending" in decisions[0].summary

    # Verify Postgres persistence via HTTP API.
    session_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    api_findings = {f["id"]: f for f in session_view["findings"]}
    assert api_findings[f_booking.id]["conflicts_with"] == [f_supplier.id]
    assert api_findings[f_supplier.id]["conflicts_with"] == [f_booking.id]

    run_detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    api_decisions = [s for s in run_detail["steps"] if s["kind"] == "decision" and s["name"] == "conflict_resolution"]
    assert len(api_decisions) == 1


def test_detect_and_link_conflicts_flight_and_charge_authority_ordering() -> None:
    ts = now()
    f_flight = Finding(
        id="fnd_flight_auth",
        issue_id="iss_1",
        claim="Flight SI 421 is cancelled due to airspace restriction.",
        data={"carrier": "SI", "number": "421", "status": "cancelled"},
        source=SourceRef(kind="flight_status", ref="SI421", label="Flight SI 421", as_of=ts),
        authority_rank=authority_rank("flight_status"),
        confidence=1.0,
    )
    f_agency = Finding(
        id="fnd_agency_stmt",
        issue_id="iss_1",
        claim="Agency stated flight SI 421 is scheduled.",
        data={"carrier": "SI", "number": "421", "status": "scheduled"},
        source=SourceRef(kind="agency_statement", ref="msg_1", label="Agency message", as_of=ts),
        authority_rank=authority_rank("agency_statement"),
        confidence=0.8,
    )
    f_policy = Finding(
        id="fnd_policy_charge",
        issue_id="iss_1",
        claim="Cancellation charge is ₹18,400.",
        data={"booking_ref": "TBOH-418230", "charge": {"amount_minor": 1_840_000, "currency": "INR"}},
        source=SourceRef(kind="booking_system", ref="TBOH-418230", label="Policy", as_of=ts),
        authority_rank=authority_rank("booking_system"),
        confidence=1.0,
    )
    f_doc = Finding(
        id="fnd_doc_charge",
        issue_id="iss_1",
        claim="Uploaded voucher shows ₹0 cancellation charge.",
        data={"booking_ref": "TBOH-418230", "charge": {"amount_minor": 0, "currency": "INR"}},
        source=SourceRef(kind="uploaded_document", ref="doc_1", label="Voucher PDF", as_of=ts),
        authority_rank=authority_rank("uploaded_document"),
        confidence=0.9,
    )

    conflicts = detect_and_link_conflicts([f_flight, f_agency, f_policy, f_doc])
    assert len(conflicts) == 2

    by_key = {c.fact_key: c for c in conflicts}
    assert by_key["flight_status:SI421"].winning_finding_id == "fnd_flight_auth"
    assert by_key["flight_status:SI421"].winning_authority_rank == 4
    assert by_key["cancellation_charge:TBOH-418230"].winning_finding_id == "fnd_policy_charge"
    assert by_key["cancellation_charge:TBOH-418230"].winning_authority_rank == 2

    assert f_flight.conflicts_with == ["fnd_agency_stmt"]
    assert f_agency.conflicts_with == ["fnd_flight_auth"]
    assert f_policy.conflicts_with == ["fnd_doc_charge"]
    assert f_doc.conflicts_with == ["fnd_policy_charge"]


# ---------------------------------------------------------------- 7. Cross-agency isolation in parallel investigators


async def test_parallel_investigators_enforce_cross_agency_isolation(api: httpx.AsyncClient) -> None:
    del api
    # priya_mns (agy_mns) tries to inspect TBOH-500101 (owned by agy_bnr) across 3 specialists in parallel.
    state = _make_state(
        session_id="ses_iso_par",
        run_id="run_iso_par",
        user="priya_mns",
        booking_ref_by_issue={"iss_1": "TBOH-500101"},
        plan=[
            PlanStep(
                id="pst_iso_bp",
                step_key="get_policy",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="travel.get_cancellation_policy",
                args={"booking_ref": "TBOH-500101"},
                investigator="booking_policy",
            ),
            PlanStep(
                id="pst_iso_sup",
                step_key="reconfirm",
                issue_id="iss_1",
                playbook_id="reconfirmation",
                playbook_version="1.0.0",
                tool="supply.reconfirm_booking",
                args={"booking_ref": "TBOH-500101"},
                investigator="supplier",
            ),
            PlanStep(
                id="pst_iso_fin",
                step_key="payments",
                issue_id="iss_1",
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="travel.get_payments",
                args={"booking_ref": "TBOH-500101"},
                investigator="finance",
            ),
        ],
    )

    out = await investigate.run(state, _hooks())
    assert all(s.status == "failed" for s in out.plan)
    assert out.findings == []
    assert "TBOH-500101" not in out.policies
    assert "TBOH-500101" not in out.bookings


# ---------------------------------------------------------------- 8. Review regression tests


def test_synthesize_travel_conditions_ignores_prose_false_positives() -> None:
    state = _make_state(
        session_id="ses_no_fp",
        run_id="run_no_fp",
        issues=[
            CaseIssue(
                id="iss_1",
                session_id="ses_no_fp",
                ordinal=1,
                summary="Cancel one-way pre-tax hotel in 48 hours and refund rs 5000 by 24 hours",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=IssueEntities(booking_refs=["TBOH-418230"]),
                status="investigating",
            )
        ],
    )
    steps = investigators.synthesize_travel_condition_steps(state)
    flight_steps = [s for s in steps if s.tool == "travel.get_flight_status"]
    advisory_steps = [s for s in steps if s.tool == "travel.get_advisories"]
    assert flight_steps == []
    assert advisory_steps == []


async def test_cap_guardrail_step_not_duplicated_when_two_waves_overflow(api: httpx.AsyncClient) -> None:
    del api
    # Wave 1 has 6 steps (hits cap at 5, skips 1, emits cap guardrail).
    # Wave 2 depends on step 0 and has 2 more steps -> also skipped, must NOT emit a duplicate cap guardrail.
    steps = [
        PlanStep(
            id=f"pst_w1_{i}",
            step_key=f"rule_w1_{i}",
            issue_id="iss_1",
            playbook_id="cancellation",
            playbook_version="1.0.0",
            tool="knowledge.get_policy_rule",
            args={"code": "waiver.force_majeure.airspace"},
            investigator="booking_policy",
        )
        for i in range(6)
    ] + [
        PlanStep(
            id=f"pst_w2_{i}",
            step_key=f"rule_w2_{i}",
            issue_id="iss_1",
            playbook_id="cancellation",
            playbook_version="1.0.0",
            tool="knowledge.get_policy_rule",
            args={"code": "refund.sla.days"},
            investigator="booking_policy",
            depends_on=["pst_w1_0"],
        )
        for i in range(2)
    ]
    state = _make_state(session_id="ses_cap_dup", run_id="run_cap_dup", plan=steps)
    out = await investigate.run(state, _hooks())

    assert len([s for s in out.plan if s.status == "done"]) == 5
    assert len([s for s in out.plan if s.status == "skipped"]) == 3
    cap_steps = [s for s in out.steps if s.kind == "guardrail" and s.name == "investigator.booking_policy.cap"]
    assert len(cap_steps) == 1


def test_detect_and_link_conflicts_checks_all_refunds_in_list() -> None:
    ts = now()
    f_sys = Finding(
        id="fnd_ref_sys",
        issue_id="iss_1",
        claim="Refunds RF-1 settled, RF-2 pending_supplier.",
        data={
            "booking_ref": "TBOH-415907",
            "refunds": [
                {"ref": "RF-1", "status": "settled"},
                {"ref": "RF-2", "status": "pending_supplier"},
            ],
        },
        source=SourceRef(kind="booking_system", ref="TBOH-415907", label="Refunds", as_of=ts),
        authority_rank=authority_rank("booking_system"),
        confidence=1.0,
    )
    f_agency = Finding(
        id="fnd_ref_agency",
        issue_id="iss_1",
        claim="Agency says RF-2 is settled.",
        data={"refund_ref": "RF-2", "refund_status": "settled"},
        source=SourceRef(kind="agency_statement", ref="msg_2", label="Agency", as_of=ts),
        authority_rank=authority_rank("agency_statement"),
        confidence=0.8,
    )
    conflicts = detect_and_link_conflicts([f_sys, f_agency])
    assert len(conflicts) == 1
    assert conflicts[0].fact_key == "refund_status:RF-2"
    assert conflicts[0].winning_finding_id == "fnd_ref_sys"
    assert f_sys.conflicts_with == ["fnd_ref_agency"]
    assert f_agency.conflicts_with == ["fnd_ref_sys"]
