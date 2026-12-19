"""Tests for M1-22 bulk disruption planning (`GET /api/v1/agent/disruptions/{disruption_id}/plan`)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import text

from opsdesk.agent import persistence
from opsdesk.agent.standins import standin_store
from opsdesk.core import db, tenancy
from opsdesk.core.ids import new_id
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now


def _h(user: str) -> dict[str, str]:
    return auth_headers(DEMO_PRINCIPALS[user])


@pytest.fixture(autouse=True)
async def _reset_standins() -> AsyncIterator[None]:
    standin_store.cache_clear()
    yield
    standin_store.cache_clear()


async def test_dxb_disruption_plan_lists_affected_bookings_with_quotes_and_drafts(api: httpx.AsyncClient) -> None:
    res = await api.get("/agent/disruptions/dsr_dxb/plan", headers=_h("vikram"))
    assert res.status_code == 200, res.text
    plan = res.json()

    assert plan["id"].startswith("bpl_")
    assert plan["disruption_id"] == "dsr_dxb"
    assert plan["state"] == "draft"
    refs = [item["booking_ref"] for item in plan["items"]]
    assert refs[0] == "TBOH-418230"
    assert "TBOH-500101" in refs

    by_ref = {item["booking_ref"]: item for item in plan["items"]}

    rao = by_ref["TBOH-418230"]
    assert rao["agency_id"] == "agy_mns"
    assert rao["quote_id"] and rao["quote_id"].startswith("qte_")
    assert rao["recommended_option"]["kind"] == "waiver_then_cancel"
    assert rao["recommended_option"]["quote_id"] == rao["quote_id"]
    assert rao["recommended_option"]["charge"] == {"amount_minor": 1_840_000, "currency": "INR"}
    assert "SI 421" in rao["issue"]
    assert "TBOH-418230" in rao["outreach_draft"]
    assert "waiver" in rao["outreach_draft"].lower()
    assert "same rate" in rao["outreach_draft"].lower()

    nair = by_ref["TBOH-500101"]
    assert nair["agency_id"] == "agy_bnr"
    assert nair["quote_id"] and nair["quote_id"].startswith("qte_")
    assert nair["recommended_option"]["kind"] == "cancel"
    assert nair["recommended_option"]["charge"] == {"amount_minor": 0, "currency": "INR"}
    assert "free" in nair["outreach_draft"].lower()

    # Persisted in agent.bulk_plan and reused on subsequent GETs.
    persisted = await persistence.get_bulk_plan_for_disruption(DEMO_PRINCIPALS["vikram"], "dsr_dxb")
    assert persisted is not None and persisted.id == plan["id"]

    again = await api.get("/agent/disruptions/dsr_dxb/plan", headers=_h("vikram"))
    assert again.status_code == 200
    assert again.json()["id"] == plan["id"]

    # Logs a real AgentRun(trigger="bulk") with recorded steps.
    runs_res = await api.get("/agent/runs", headers=_h("vikram"))
    assert runs_res.status_code == 200
    bulk_runs = [r for r in runs_res.json()["items"] if r["trigger"] == "bulk"]
    assert bulk_runs, "Expected an AgentRun with trigger='bulk'"
    detail_res = await api.get(f"/agent/runs/{bulk_runs[0]['id']}", headers=_h("vikram"))
    assert detail_res.status_code == 200
    step_names = [s["name"] for s in detail_res.json()["steps"]]
    assert "travel.get_booking" in step_names
    assert "transactions.quote_operation" in step_names
    assert "bulk_plan.generate" in step_names


async def test_bulk_plan_reads_seeded_travel_disruption_row(api: httpx.AsyncClient) -> None:
    disruption_id = new_id("dsr")
    ts = now()
    details = {
        "id": disruption_id,
        "kind": "airspace_closure",
        "airports": ["DXB"],
        "window_from": ts.isoformat(),
        "window_to": (ts + timedelta(hours=24)).isoformat(),
        "detected_at": ts.isoformat(),
        "affected_booking_refs": ["TBOH-418230"],
        "source_refs": [
            {
                "kind": "official_advisory",
                "ref": "adv_dxb_airspace",
                "label": "GCAA DXB airspace restriction",
                "as_of": ts.isoformat(),
            }
        ],
    }
    with tenancy.use(tenancy.system_principal()):
        async with db.session() as dbs:
            await dbs.execute(
                text(
                    "INSERT INTO travel.disruption (id, active_key, kind, window_from, window_to, details) "
                    "VALUES (:id, :active_key, :kind, :window_from, :window_to, CAST(:details AS jsonb))"
                ),
                {
                    "id": disruption_id,
                    "active_key": f"test:{disruption_id}",
                    "kind": "airspace_closure",
                    "window_from": ts,
                    "window_to": ts + timedelta(hours=24),
                    "details": json.dumps(details),
                },
            )

    res = await api.get(f"/agent/disruptions/{disruption_id}/plan", headers=_h("esha"))
    assert res.status_code == 200, res.text
    plan = res.json()
    assert plan["disruption_id"] == disruption_id
    assert [i["booking_ref"] for i in plan["items"]] == ["TBOH-418230"]
    assert plan["items"][0]["quote_id"].startswith("qte_")
    assert plan["items"][0]["recommended_option"]["kind"] == "waiver_then_cancel"


async def test_bulk_plan_skips_already_cancelled_bookings(api: httpx.AsyncClient) -> None:
    disruption_id = new_id("dsr")
    ts = now()
    details = {
        "id": disruption_id,
        "kind": "flight_cancellations",
        "airports": ["HKT", "DXB"],
        "window_from": ts.isoformat(),
        "window_to": (ts + timedelta(hours=24)).isoformat(),
        "detected_at": ts.isoformat(),
        "affected_booking_refs": ["TBOH-415907", "TBOH-418230"],  # 415907 is already cancelled
        "source_refs": [],
    }
    with tenancy.use(tenancy.system_principal()):
        async with db.session() as dbs:
            await dbs.execute(
                text(
                    "INSERT INTO travel.disruption (id, active_key, kind, window_from, window_to, details) "
                    "VALUES (:id, :active_key, :kind, :window_from, :window_to, CAST(:details AS jsonb))"
                ),
                {
                    "id": disruption_id,
                    "active_key": f"test:{disruption_id}",
                    "kind": "flight_cancellations",
                    "window_from": ts,
                    "window_to": ts + timedelta(hours=24),
                    "details": json.dumps(details),
                },
            )

    res = await api.get(f"/agent/disruptions/{disruption_id}/plan", headers=_h("vikram"))
    assert res.status_code == 200, res.text
    assert [i["booking_ref"] for i in res.json()["items"]] == ["TBOH-418230"]


def test_bulk_plan_m3_schema_extractors() -> None:
    from opsdesk.agent.bulk_plan import _extract_booking_meta, _extract_date_change, _policy_charge_tier_hours

    m3_booking = {
        "booking_ref": "TBOH-999001",
        "agency_id": "agy_mns",
        "status": "confirmed",
        "items": [
            {
                "type": "hotel",
                "hotel": {"name": "Desert Pearl", "city": "Dubai", "nights": 3},
                "check_in": "2026-12-22",
            },
            {
                "type": "flight",
                "flight": {"carrier": "SI", "number": "421", "departure_at": "2026-12-22T08:00:00Z"},
            },
        ],
    }
    meta = _extract_booking_meta(m3_booking, "TBOH-999001")
    assert meta.hotel == "Desert Pearl"
    assert meta.city == "Dubai"
    assert meta.check_in_iso == "2026-12-22"
    assert (meta.flight_carrier, meta.flight_number, meta.flight_date) == ("SI", "421", "2026-12-22")

    m3_alts = {
        "alternatives": [
            {
                "kind": "date_change",
                "description": "Move the stay to 2026-12-23",
                "price_difference": {"amount_minor": 0, "currency": "INR"},
                "available": True,
            }
        ]
    }
    dc = _extract_date_change(m3_alts)
    assert dc is not None and dc["same_rate"] is True and dc["description"] == "Move the stay to 2026-12-23"

    m3_policy = {
        "tiers": [{"label": "free"}, {"label": "1 night"}],
        "current_tier_index": 1,
    }
    _, tier_label, _ = _policy_charge_tier_hours(m3_policy)
    assert tier_label == "1 night"


async def test_bulk_plan_rbac_and_404(api: httpx.AsyncClient) -> None:
    assert (await api.get("/agent/disruptions/dsr_dxb/plan", headers=_h("anita"))).status_code == 403
    assert (await api.get("/agent/disruptions/dsr_dxb/plan", headers=_h("priya_mns"))).status_code == 403
    assert (await api.get("/agent/disruptions/dsr_dxb/plan")).status_code == 401
    assert (await api.get("/agent/disruptions/dsr_unknown_999/plan", headers=_h("vikram"))).status_code == 404
