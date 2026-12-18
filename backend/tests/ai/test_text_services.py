import pytest

from opsdesk.ai import intents
from opsdesk.ai.embeddings import DIMS, HashEmbedder, cosine
from opsdesk.ai.public import extract_themes, redact, suggest_intents


@pytest.fixture(autouse=True)
def hash_embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(intents, "get_embedder", HashEmbedder)
    monkeypatch.setattr(intents, "_example_vectors", {})


async def test_hash_embedder_is_deterministic_unit_384() -> None:
    a, b, c = await HashEmbedder().embed(["cancel the hotel", "cancel the hotel", "wheelchair access"])
    assert len(a) == DIMS and a == b
    assert abs(cosine(a, a) - 1) < 1e-9 and cosine(a, c) < 0.5


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Please cancel TBOH-418230, the guests are not travelling", "cancellation"),
        ("Where is the refund for TBOH-417904? Still not received", "refund_status"),
        ("One traveller needs a wheelchair at the hotel", "special_assistance"),
        ("Can you send the GST invoice", "invoice_request"),
    ],
)
async def test_suggest_intents_top_pick(text: str, code: str) -> None:
    out = await suggest_intents(text)
    assert out[0].code == code
    assert 0 < out[0].confidence <= 0.95 and out[0].rationale
    assert [s.confidence for s in out] == sorted((s.confidence for s in out), reverse=True)


async def test_suggest_intents_falls_back_to_other() -> None:
    out = await suggest_intents("zzz qqq")
    assert out[0].code == "other" and out[0].rationale


async def test_extract_themes_groups_by_intent_and_reuses_labels() -> None:
    out = await extract_themes(
        [
            {"ticket_id": "tkt_a", "title": "Refund late", "intent_code": "refund_status"},
            {"ticket_id": "tkt_b", "title": "?", "intent_code": "made_up"},
        ],
        existing=[{"label": "refund STATUS"}],
    )
    assert [(t.ticket_id, t.theme_label) for t in out] == [("tkt_a", "refund STATUS"), ("tkt_b", "Other")]


def test_redact_masks_identifiers_but_keeps_business_keys() -> None:
    text = (
        "Mail ops.desk@example.test or call +91 98765 43210. Card 4111 1111 1111 1111, passport K1234567, "
        "PAN ABCDE1234F. Booking TBOH-418230, ticket OD-00042, PNR X7K2LQ, ₹18,400 on 2026-12-20, refund RF-20417."
    )
    out = redact(text)
    for secret in ("ops.desk@", "98765", "4111", "K1234567", "ABCDE1234F"):
        assert secret not in out
    for kept in ("TBOH-418230", "OD-00042", "X7K2LQ", "₹18,400", "2026-12-20", "RF-20417"):
        assert kept in out
