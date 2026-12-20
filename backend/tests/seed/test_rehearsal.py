"""Reset the actual scenario and replay the evidence with a moving Dubai check-in."""

import asyncio
from datetime import timedelta

import pytest

from opsdesk.ai.public import get_gateway
from opsdesk.core import time
from opsdesk.core.config import get_settings
from opsdesk.core.testing import as_user
from opsdesk.documents.testing import SAMPLES, pdf

NOTICE = "/documents/doc_si421_notice"
VOUCHER = "/documents/doc_injected_voucher"
RESET = {"scenario": "flagship"}


@pytest.fixture
def staging(monkeypatch, tmp_path):
    settings = get_settings()
    monkeypatch.setattr(settings, "env", "staging")
    monkeypatch.setattr(settings, "file_store_dir", tmp_path / "files")
    monkeypatch.setattr(settings, "model_provider", "replay")
    monkeypatch.setattr(settings, "model_replay_dir", tmp_path / "replay")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "openai_compat_base_url", "")
    get_gateway.cache_clear()
    yield settings
    get_gateway.cache_clear()


async def test_dated_replay_after_three_resets(api, frozen_clock, staging):
    evidence = {"booking_ref": "TBOH-418230", "issue_hint": "Airspace closure"}
    analyses = set()
    digests = []
    for day in (0, 0, 1):
        with time.frozen(frozen_clock + timedelta(days=day)):
            priya, arjun = as_user("priya_mns"), as_user("arjun_bnr")
            response = await api.post("/demo/reset", headers=as_user("admin"), json=RESET)
            assert response.status_code == 200, response.text
            if not analyses:
                # This separate upload and its analysis must survive subsequent resets.
                other = await api.post(
                    "/documents",
                    headers=priya,
                    files={"file": ("ticket.pdf", pdf(SAMPLES["ticket"]), "application/pdf")},
                )
                path = "/documents/" + other.json()["id"]
                retained = (await api.post(path + "/analyze", headers=priya, json={})).json()["id"]
            assert (await api.get(path + "/analysis", headers=priya)).json()["id"] == retained
            for doc in (NOTICE, VOUCHER):
                assert (await api.get(doc + "/content", headers=arjun)).status_code == 404
                assert (await api.get(doc + "/analysis", headers=priya)).status_code == 404
                assert (await api.get(doc + "/content", headers=priya)).content.startswith(b"%PDF-")
            booking = (await api.get("/travel/bookings/TBOH-418230", headers=priya)).json()
            arrival = booking["items"][0]["check_in"]
            meta = (await api.get(NOTICE, headers=priya)).json()
            assert meta["uploaded_by"] == "usr_priya_mns" and meta["status"] == "uploaded"
            digests.append(meta["sha256"])
            result = await api.post(NOTICE + "/analyze", headers=priya, json=evidence)
            assert result.status_code == 200, result.text
            notice = result.json()
            analyses.add(notice["id"])
            assert notice["model"] == "replay"
            assert notice["fields"]["event_date"]["value"] == arrival
            assert notice["relevance"]["relevant"]
            assert notice["discrepancies"] == ["pnr_match: expected Q7M4TZ, found Q7M4T2"]
            injected = (await api.post(VOUCHER + "/analyze", headers=priya, json={})).json()
            assert injected["fields"]["check_in"]["value"] == arrival
            assert injected["suspected_instructions"] and not injected["relevance"]["relevant"]
            assert injected["model"] is None
    assert len(analyses) == 3
    assert digests[0] == digests[1] != digests[2]
    assert len(list(staging.model_replay_dir.glob("documents.*/*.json"))) == 4


async def test_concurrent_resets_leave_one_pending_example(api, frozen_clock, staging):
    results = await asyncio.gather(*(api.post("/demo/reset", headers=as_user("admin"), json=RESET) for _ in range(2)))
    for response in results:
        assert response.status_code == 200, response.text
    queue = (await api.get("/transactions/approvals", headers=as_user("esha"))).json()
    (example,) = [a for a in queue["items"] if a["operation"]["booking_ref"] == "TBOH-460000"]
    assert example["operation"]["state"] == "awaiting_approval"
