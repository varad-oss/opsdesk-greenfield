import httpx
import pytest

from opsdesk.core.testing import as_user

pytestmark = pytest.mark.usefixtures("demo_world")


async def test_managers_see_themes_with_sample_tickets(api: httpx.AsyncClient) -> None:
    themes = (await api.get("/insights/themes", params={"window": "7d"}, headers=as_user("esha"))).json()
    assert {t["label"] for t in themes} == {"refund delay", "airspace disruption", "name correction", "overbooking"}
    for theme in themes:
        page = (await api.get(f"/insights/themes/{theme['id']}/tickets", headers=as_user("esha"))).json()
        assert [t["id"] for t in page["items"]] == theme["sample_ticket_ids"]
    assert (await api.get("/insights/themes", headers=as_user("anita"))).status_code == 403
    assert (await api.get("/insights/themes/thm_missing/tickets", headers=as_user("vikram"))).status_code == 404


async def test_a_lead_links_a_theme_to_product_work(api: httpx.AsyncClient) -> None:
    url, body = "/insights/themes/thm_refund_delay/product-link", {"system": "jira", "key_or_url": "PAY-12"}
    assert (await api.post(url, json=body, headers=as_user("esha"))).status_code == 403
    assert (await api.post(url, json=body, headers=as_user("vikram"))).json()["key_or_url"] == "PAY-12"
    themes = (await api.get("/insights/themes", headers=as_user("vikram"))).json()
    assert next(t for t in themes if t["id"] == "thm_refund_delay")["product_link"]["key_or_url"] == "PAY-12"
    unsafe = {"system": "url", "key_or_url": "javascript:alert(1)"}
    assert (await api.post(url, json=unsafe, headers=as_user("vikram"))).status_code == 422


async def test_recompute_returns_a_job(api: httpx.AsyncClient) -> None:
    assert (await api.post("/insights/recompute", headers=as_user("vikram"))).json()["job_id"].startswith("job_")
    assert (await api.post("/insights/recompute", headers=as_user("esha"))).status_code == 403
