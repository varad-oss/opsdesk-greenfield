"""Use valid references to distinguish idempotency from the booking ownership check."""

from opsdesk.core.testing import as_user
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load


async def test_identical_keys_do_not_cross_agencies(api, frozen_clock):
    await load(flagship(frozen_clock))

    async def create(user, agency, ref):
        return await api.post(
            "/tickets",
            headers=as_user(user) | {"Idempotency-Key": "same-travel-key"},
            json={
                "title": "Waiting for a refund",
                "description": "Please check the payment.",
                "intent_code": "refund_status",
                "agency_id": "agy_" + agency,
                "requester_id": "usr_" + user,
                "booking_ref": ref,
                "created_via": "portal",
            },
        )

    a = await create("priya_mns", "mns", "TBOH-415907")
    refused = await create("arjun_bnr", "bnr", "TBOH-415907")
    b = await create("arjun_bnr", "bnr", None)
    assert a.status_code == 201, a.text
    assert refused.status_code == 422 and refused.json()["code"] == "validation_failed"
    assert "Kapoor" not in refused.text
    assert b.status_code == 201, b.text
    assert a.json()["id"] != b.json()["id"]
