"""Tests for M1-19: stronger suggest_intents (kNN + LLM fallback) and extract_themes (embed + cluster + LLM naming)."""

import asyncio
import json
from typing import Any

import pytest

from opsdesk.ai import intents, themes
from opsdesk.ai.embeddings import HashEmbedder
from opsdesk.ai.gateway import Budget, ModelGateway, ModelRequest, ModelResponse
from opsdesk.ai.public import INTENTS, ThemeItem, extract_themes, suggest_intents
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money

# Held-out 36-case synthetic benchmark: 2 fresh phrasings per intent across all 18 frozen codes.
SYNTHETIC_BENCHMARK: list[tuple[str, str]] = [
    ("Customer cancelled the holiday, please cancel booking TBOH-99102", "cancellation"),
    ("We want to drop the booking for Singapore immediately", "cancellation"),
    ("Traveller was hospitalised, requesting a cancellation fee waiver from the property", "cancellation_waiver"),
    ("Can the hotel allow free cancellation with no penalty due to emergency?", "cancellation_waiver"),
    ("Client wants to postpone check-in from Friday to Monday", "amendment_dates"),
    ("Please extend the reservation by two additional nights", "amendment_dates"),
    ("Voucher has wrong spelling of the passenger surname, please fix it", "amendment_name"),
    ("Need a name correction on the confirmation before arrival", "amendment_name"),
    ("Guest wants to upgrade from standard room to a sea-view suite with breakfast", "amendment_room"),
    ("Please change the room type from double to twin beds", "amendment_room"),
    ("Two weeks passed and refund still not received in our account", "refund_status"),
    ("Checking where is the refund for our cancelled Jaipur hotel", "refund_status"),
    ("Short refund received, the hotel deducted an extra night unfairly", "refund_dispute"),
    ("We dispute the refund amount, Rs 6,000 was cut without reason", "refund_dispute"),
    ("Please reconfirm with the property and send us the confirmation number", "reconfirmation"),
    ("Can you check if the booking is confirmed at the hotel front desk?", "reconfirmation"),
    ("Please request early check-in and a high floor room for our VIPs", "special_request"),
    ("Family wants adjoining rooms and a baby crib if possible", "special_request"),
    ("Passenger uses a wheelchair and needs an accessible room on ground floor", "special_assistance"),
    ("Senior citizen guest has mobility issues and needs special assistance", "special_assistance"),
    ("Supplier marked the reservation as no-show after delayed check-in", "no_show"),
    ("Guest did not arrive on day one and was charged a no-show penalty", "no_show"),
    ("Hotel overbooked tonight and relocated our clients to another property", "overbooking_relocation"),
    ("Property said no rooms left on arrival and walked the guests", "overbooking_relocation"),
    ("Our corporate card was charged twice during checkout, please refund duplicate", "payment_issue"),
    ("Payment failed on portal even though money was debited from bank", "payment_issue"),
    ("Could you share the GST invoice for booking TBOH-88120?", "invoice_request"),
    ("Accounts department needs the tax invoice and receipt copy", "invoice_request"),
    ("Air India flight cancelled so travellers cannot reach the resort tonight", "disruption_flight"),
    ("Flight delayed by 8 hours and guests missed their connection", "disruption_flight"),
    ("Severe storm and government travel advisory closed the airport", "disruption_advisory"),
    ("Airspace closure across the region halted all departures", "disruption_advisory"),
    ("Clients reported dirty bathroom, broken AC, and rude reception staff", "supplier_complaint"),
    ("Formal complaint about poor service and room not as described", "supplier_complaint"),
    ("Where can I download the monthly agency statement?", "other"),
    ("How do we reset a sub-agent password in the portal?", "other"),
]


@pytest.fixture(autouse=True)
def hash_embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(intents, "get_embedder", HashEmbedder)
    monkeypatch.setattr(themes, "get_embedder", HashEmbedder)
    monkeypatch.setattr(intents, "_example_vectors", {})
    monkeypatch.setattr(intents, "_example_embedder_name", "")


def _fake_gateway(payload: dict[str, Any], seen: list[ModelRequest]) -> ModelGateway:
    class FakeProvider:
        name = "fake"

        async def __call__(self, req: ModelRequest, model: str) -> ModelResponse:
            seen.append(req)
            return ModelResponse(text=json.dumps(payload), provider="scripted", model="fake")

    return ModelGateway(
        FakeProvider(),
        {"fast": "claude-haiku-x", "smart": "claude-sonnet-x"},
        Budget(Money.rupees(25)),
    )


async def test_synthetic_benchmark_accuracy_beats_baseline() -> None:
    assert {code for _, code in SYNTHETIC_BENCHMARK} == set(INTENTS)
    top1 = 0
    top3 = 0
    for text, expected in SYNTHETIC_BENCHMARK:
        suggestions = await suggest_intents(text, limit=3)
        assert suggestions
        codes = [s.code for s in suggestions]
        assert all(c in INTENTS for c in codes)
        assert [s.confidence for s in suggestions] == sorted((s.confidence for s in suggestions), reverse=True)
        assert all(0.05 <= s.confidence <= 0.95 and s.rationale for s in suggestions)
        if codes[0] == expected:
            top1 += 1
        if expected in codes:
            top3 += 1

    # I0 baseline was ~74% top-1 on diverse synthetic phrasing; M1-19 must clear 90%+ top-1 and 95%+ top-3.
    assert top1 / len(SYNTHETIC_BENCHMARK) >= 0.90
    assert top3 / len(SYNTHETIC_BENCHMARK) >= 0.95


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Please cancel TBOH-1001 and ask the hotel to waive the cancellation fee", "cancellation_waiver"),
        ("Refund is short by Rs 3,000, too much deducted on cancellation", "refund_dispute"),
        ("IndiGo flight cancelled so the guests cannot reach the hotel tonight", "disruption_flight"),
        ("Please request a wheelchair accessible room for an elderly guest", "special_assistance"),
    ],
)
async def test_sibling_disambiguation(text: str, expected: str) -> None:
    out = await suggest_intents(text, limit=3)
    assert out[0].code == expected


async def test_suggest_intents_uses_llm_fallback_when_confidence_below_threshold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[ModelRequest] = []
    gw = _fake_gateway(
        {
            "suggestions": [
                {"code": "invented_code", "confidence": 0.99, "rationale": "should be dropped"},
                {"code": "cancellation_waiver", "confidence": 0.84, "rationale": "bereavement waiver request"},
                {"code": "cancellation", "confidence": 0.52, "rationale": "cancellation requested"},
            ]
        },
        seen,
    )
    monkeypatch.setattr(intents, "get_gateway", lambda: gw)

    out = await suggest_intents(
        "Bereavement in family, mail ops@example.test or +91 98765 43210 about deposit return",
        booking_ref="TBOH-418230",
        limit=2,
    )
    assert len(seen) == 1
    assert seen[0].purpose == "intents.suggest"
    prompt = seen[0].messages[0].content
    assert "TBOH-418230" in prompt
    assert "ops@example.test" not in prompt and "98765" not in prompt
    assert [s.code for s in out] == ["cancellation_waiver", "cancellation"]
    assert out[0].confidence == 0.84 and "bereavement" in out[0].rationale


async def test_suggest_intents_skips_llm_when_knn_is_confident(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ModelRequest] = []
    gw = _fake_gateway({"suggestions": [{"code": "other", "confidence": 0.9, "rationale": "unused"}]}, seen)
    monkeypatch.setattr(intents, "get_gateway", lambda: gw)

    out = await suggest_intents("Please send the GST tax invoice for booking TBOH-418230")
    assert out[0].code == "invoice_request"
    assert out[0].confidence >= intents.LLM_FALLBACK_THRESHOLD
    assert seen == []


async def test_suggest_intents_degrades_gracefully_when_llm_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenProvider:
        name = "broken"

        async def __call__(self, req: ModelRequest, model: str) -> ModelResponse:
            raise ProblemError("upstream_unavailable", detail="down")

    gw = ModelGateway(
        BrokenProvider(),
        {"fast": "claude-haiku-x"},
        Budget(Money.rupees(25)),
    )
    monkeypatch.setattr(intents, "get_gateway", lambda: gw)

    out = await suggest_intents("zzz qqq")
    assert out[0].code == "other" and out[0].confidence < 0.4


async def test_suggest_intents_rebuilds_cache_when_embedder_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    class AltEmbedder(HashEmbedder):
        name = "alt-hash"

    await suggest_intents("Send GST invoice")
    assert intents._example_embedder_name == "hash"

    monkeypatch.setattr(intents, "get_embedder", AltEmbedder)
    out = await suggest_intents("Send GST invoice")
    assert intents._example_embedder_name == "alt-hash"
    assert out[0].code == "invoice_request"


async def test_extract_themes_empty_input() -> None:
    assert await extract_themes([]) == []


async def test_extract_themes_clusters_untagged_tickets_and_reuses_similar_existing_labels() -> None:
    items = [
        ThemeItem(ticket_id="t1", title="Airspace closure halted flights", description="Regional airspace closed."),
        ThemeItem(ticket_id="t2", title="Flights grounded by airspace closure", description="Airspace shut down."),
        ThemeItem(ticket_id="t3", title="Card charged twice at checkout", description="Duplicate payment debited."),
        ThemeItem(ticket_id="t4", title="Wallet debited twice for payment", description="Duplicate payment on retry."),
    ]
    out = await extract_themes(items, existing=[{"label": "airspace disruption"}, {"label": "refund delay"}])
    by_id = {a.ticket_id: a for a in out}
    assert [a.ticket_id for a in out] == ["t1", "t2", "t3", "t4"]
    # Both airspace tickets cluster together and reuse the semantically similar existing label.
    assert by_id["t1"].theme_label == "airspace disruption"
    assert by_id["t2"].theme_label == "airspace disruption"
    # Both payment tickets cluster together under a distinct non-Other theme.
    assert by_id["t3"].theme_label == by_id["t4"].theme_label
    assert by_id["t3"].theme_label not in ("Other", "airspace disruption", "refund delay")


async def test_extract_themes_does_not_conflate_refund_dispute_with_refund_delay() -> None:
    out = await extract_themes(
        [
            ThemeItem(
                ticket_id="t_disp",
                title="Short refund credited",
                description="Excess cancellation fee deducted.",
                intent_code="refund_dispute",
            )
        ],
        existing=[{"label": "refund delay"}],
    )
    assert out[0].theme_label == "Refund dispute"


async def test_extract_themes_uses_llm_cluster_naming_with_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ModelRequest] = []
    gw = _fake_gateway(
        {
            "clusters": [
                {"cluster_id": 0, "theme_label": "Gulf airspace disruption", "confidence": 0.91},
                {"cluster_id": 1, "theme_label": "Duplicate gateway charges", "confidence": 0.87},
            ]
        },
        seen,
    )
    monkeypatch.setattr(themes, "get_gateway", lambda: gw)

    items = [
        ThemeItem(
            ticket_id="t1",
            title="Airspace shut down over Gulf",
            description="Contact guest@example.test or +91 98765 43210 about TBOH-418230",
        ),
        ThemeItem(
            ticket_id="t2",
            title="Duplicate payment debited",
            description="Card 4111 1111 1111 1111 charged twice",
        ),
    ]
    out = await extract_themes(items, existing=[{"label": "airspace disruption"}])
    assert len(seen) == 1
    assert seen[0].purpose == "themes.extract"
    prompt = seen[0].messages[0].content
    assert "guest@example.test" not in prompt and "98765" not in prompt and "4111 1111" not in prompt
    assert "TBOH-418230" in prompt
    # Cluster 0 matches existing "airspace disruption" semantically; Cluster 1 keeps the LLM name.
    assert out[0].theme_label == "airspace disruption"
    assert out[1].theme_label == "Duplicate gateway charges"
    assert 0.5 <= out[1].confidence <= 0.95


async def test_suggest_intents_confidence_is_invariant_to_limit() -> None:
    text = "Guest wants to cancel booking TBOH-418230 and ask for a refund status update"
    top1 = await suggest_intents(text, limit=1)
    top3 = await suggest_intents(text, limit=3)
    assert top1[0] == top3[0]


async def test_suggest_intents_blank_text_skips_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ModelRequest] = []
    gw = _fake_gateway({"suggestions": [{"code": "cancellation", "confidence": 0.9, "rationale": "unused"}]}, seen)
    monkeypatch.setattr(intents, "get_gateway", lambda: gw)

    out = await suggest_intents("   \n\t  ")
    assert out[0].code == "other" and out[0].confidence == 0.3
    assert seen == []


async def test_extract_themes_reuses_single_word_existing_theme_and_skips_llm_on_junk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[ModelRequest] = []
    gw = _fake_gateway({"clusters": [{"cluster_id": 0, "theme_label": "Unused", "confidence": 0.9}]}, seen)
    monkeypatch.setattr(themes, "get_gateway", lambda: gw)

    junk = await extract_themes([ThemeItem(ticket_id="t_junk", title="?", description="   ")])
    assert junk[0].theme_label == "Other"
    assert seen == []

    monkeypatch.undo()
    monkeypatch.setattr(intents, "get_embedder", HashEmbedder)
    monkeypatch.setattr(themes, "get_embedder", HashEmbedder)
    monkeypatch.setattr(intents, "_example_vectors", {})
    monkeypatch.setattr(intents, "_example_embedder_name", "")

    out = await extract_themes(
        [
            ThemeItem(ticket_id="t1", title="Hotel overbooked tonight", description="Guests walked to another hotel."),
            ThemeItem(ticket_id="t2", title="Property overbooked our rooms", description="No rooms available."),
        ],
        existing=[{"label": "overbooking"}],
    )
    assert [a.theme_label for a in out] == ["overbooking", "overbooking"]


async def test_suggest_intents_punctuation_only_skips_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ModelRequest] = []
    gw = _fake_gateway({"suggestions": [{"code": "cancellation", "confidence": 0.9, "rationale": "unused"}]}, seen)
    monkeypatch.setattr(intents, "get_gateway", lambda: gw)

    out = await suggest_intents("??? ... !!!")
    assert out[0].code == "other" and out[0].confidence == 0.3
    assert seen == []


async def test_suggest_intents_cold_start_builds_example_index_once(monkeypatch: pytest.MonkeyPatch) -> None:
    batch_calls = 0

    class CountingEmbedder(HashEmbedder):
        name = "counting-hash"

        async def embed(self, texts: list[str]) -> list[list[float]]:
            nonlocal batch_calls
            if len(texts) > 1:
                batch_calls += 1
            await asyncio.sleep(0)
            return await super().embed(texts)

    monkeypatch.setattr(intents, "get_embedder", CountingEmbedder)
    results = await asyncio.gather(*(suggest_intents("Send GST invoice") for _ in range(5)))
    assert batch_calls == 1
    assert all(r[0].code == "invoice_request" for r in results)


async def test_extract_themes_normalizes_lowercase_llm_other(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ModelRequest] = []
    gw = _fake_gateway({"clusters": [{"cluster_id": 0, "theme_label": "  other  ", "confidence": 0.4}]}, seen)
    monkeypatch.setattr(themes, "get_gateway", lambda: gw)

    out = await extract_themes(
        [ThemeItem(ticket_id="t_misc", title="General portal inquiry", description="Weekend hours?")]
    )
    assert out[0].theme_label == "Other"
    assert out[0].confidence <= 0.45


async def test_extract_themes_fastembed_does_not_misfile_unrelated_tickets_under_existing_themes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #77: default fastembed embeddings must not collapse unrelated tickets into 'refund delay'."""
    pytest.importorskip("fastembed")
    from opsdesk.ai.embeddings import FastEmbedder

    emb = FastEmbedder()
    monkeypatch.setattr(intents, "get_embedder", lambda: emb)
    monkeypatch.setattr(themes, "get_embedder", lambda: emb)

    items = [
        ThemeItem(
            ticket_id="tkt_10941",
            title="Cancel Lotus Bay for the Kapoor family",
            description="Please cancel the Phuket stay.",
            intent_code="cancellation",
        ),
        ThemeItem(
            ticket_id="tkt_10972",
            title="Guest charged twice for one room",
            description="The card shows two payments for one booking.",
            intent_code="payment_issue",
        ),
        ThemeItem(
            ticket_id="tkt_10979",
            title="Hotel refuses a confirmed early check-in",
            description="Early check-in was confirmed in writing.",
            intent_code="supplier_complaint",
        ),
        ThemeItem(
            ticket_id="tkt_11002",
            title="Cancel before the free deadline passes",
            description="Please cancel while it is still free.",
            intent_code="cancellation",
        ),
        ThemeItem(
            ticket_id="tkt_journey_e",
            title="Need a GST invoice, 123456",
            description="Please send the tax invoice for our last booking.",
            intent_code="invoice_request",
        ),
    ]
    existing = [
        {"label": "airspace disruption"},
        {"label": "name correction"},
        {"label": "overbooking"},
        {"label": "refund delay"},
    ]

    for existing_themes in ([], existing):
        out = await extract_themes(items, existing=existing_themes)
        by_id = {a.ticket_id: a.theme_label for a in out}
        assert by_id["tkt_10941"] == "Cancellation"
        assert by_id["tkt_11002"] == "Cancellation"
        assert by_id["tkt_10972"] == "Payment issue"
        assert by_id["tkt_10979"] == "Supplier complaint"
        assert by_id["tkt_journey_e"] == "Invoice request"

    # Sibling intents must stay in separate clusters and not collapse into each other or into 'refund delay',
    # while refund_status still reuses 'refund delay'.
    sibling_out = await extract_themes(
        [
            ThemeItem(
                ticket_id="t_disp",
                title="Short refund credited",
                description="Excess cancellation fee deducted.",
                intent_code="refund_dispute",
            ),
            ThemeItem(
                ticket_id="t_stat",
                title="Kapoor refund has not arrived",
                description="The Phuket booking is cancelled but no refund came.",
                intent_code="refund_status",
            ),
            ThemeItem(
                ticket_id="t_waiv",
                title="Requesting cancellation fee waiver for medical emergency",
                description="Please waive the penalty on this cancellation.",
                intent_code="cancellation_waiver",
            ),
            ThemeItem(
                ticket_id="t_canc",
                title="Cancel TBOH-12345",
                description="",
                intent_code="cancellation",
            ),
            ThemeItem(
                ticket_id="t_canc2",
                title="Guest fell sick, drop Dubai reservation",
                description="Need to cancel stay",
                intent_code="cancellation",
            ),
        ],
        existing=existing,
    )
    sibling_by_id = {a.ticket_id: a.theme_label for a in sibling_out}
    assert sibling_by_id["t_disp"] == "Refund dispute"
    assert sibling_by_id["t_stat"] == "refund delay"
    assert sibling_by_id["t_waiv"] == "Cancellation charge waiver"
    assert sibling_by_id["t_canc"] == "Cancellation"
    assert sibling_by_id["t_canc2"] == "Cancellation"

    # Untagged tickets cluster coherently and reuse matching existing labels without collapsing unrelated ones.
    untagged_out = await extract_themes(
        [
            ThemeItem(ticket_id="u1", title="Airspace closure halted flights", description="Regional airspace closed."),
            ThemeItem(ticket_id="u2", title="Flights grounded by airspace closure", description="Airspace shut down."),
            ThemeItem(ticket_id="u3", title="Card charged twice at checkout", description="Duplicate payment debited."),
            ThemeItem(ticket_id="u4", title="Need a GST invoice", description="Please send the tax invoice."),
        ],
        existing=existing,
    )
    untagged_by_id = {a.ticket_id: a.theme_label for a in untagged_out}
    assert untagged_by_id["u1"] == "airspace disruption"
    assert untagged_by_id["u2"] == "airspace disruption"
    assert untagged_by_id["u3"] == "Payment issue"
    assert untagged_by_id["u4"] == "Invoice request"


def test_theme_thresholds_are_calibrated_per_embedder() -> None:
    hash_t = themes._thresholds_for("hash")
    alt_hash_t = themes._thresholds_for("alt-hash")
    sem_t = themes._thresholds_for("fastembed")
    unknown_t = themes._thresholds_for("openai")
    assert hash_t == alt_hash_t
    assert sem_t == unknown_t
    assert sem_t.cluster_same_intent > hash_t.cluster_same_intent
    assert sem_t.cluster_untagged > hash_t.cluster_untagged
    assert sem_t.cluster_cross_intent > hash_t.cluster_cross_intent
    assert sem_t.existing_reuse > hash_t.existing_reuse
    assert sem_t.existing_reuse_soft > hash_t.existing_reuse_soft
    assert sem_t.cluster_same_intent <= sem_t.cluster_untagged <= sem_t.cluster_cross_intent
    assert sem_t.existing_reuse_soft <= sem_t.existing_reuse


async def test_semantic_soft_reuse_preserves_siblings_and_multiword_specificity() -> None:
    pytest.importorskip("fastembed")
    from opsdesk.ai.embeddings import FastEmbedder

    embedder = FastEmbedder()
    sem_t = themes._thresholds_for(embedder.name)

    # Under soft=True (LLM-named cluster reuse), sibling intents must not collapse into broader themes.
    existing_siblings = ["refund delay", "cancellation"]
    sibling_known = {lbl.casefold(): lbl for lbl in existing_siblings}
    sibling_vecs = await embedder.embed(existing_siblings)
    for proposed in ("Refund dispute", "Cancellation charge waiver"):
        (pvec,) = await embedder.embed([proposed])
        assert (
            themes._match_existing_label(
                proposed,
                pvec,
                pvec,
                "",
                sibling_known,
                existing_siblings,
                sibling_vecs,
                soft=True,
                thresholds=sem_t,
            )
            == proposed
        )

    # Multi-word coverage match strictly outranks a single-word match under soft=True.
    # Order single-word first so winning cannot rely on list order.
    single_then_multi = ["refund", "refund delay"]
    single_then_multi_known = {lbl.casefold(): lbl for lbl in single_then_multi}
    zero_vecs = [[0.0, 0.0], [0.0, 0.0]]
    winner = themes._match_existing_label(
        "refund delays",
        [0.0, 0.0],
        [0.0, 0.0],
        "refund delays",
        single_then_multi_known,
        single_then_multi,
        zero_vecs,
        soft=True,
        thresholds=sem_t,
    )
    assert winner == "refund delay"
