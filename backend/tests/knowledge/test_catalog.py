"""Versioned Markdown, section-level attribution and ranking."""

from datetime import date

import pytest

from opsdesk.core import tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.knowledge.catalog import KnowledgeSection, parse
from opsdesk.knowledge.public import rank
from opsdesk.knowledge.testing import FakeKnowledge
from opsdesk.seed.scenarios.flagship import flagship


def sample(at):
    return KnowledgeSection.model_validate(flagship(at).sections["knowledge"])


def test_catalog_is_complete_and_deterministic(frozen_clock):
    section = sample(frozen_clock)
    chunks, rules = parse(section, frozen_clock.date())
    assert len(chunks) == len({c.id for c in chunks}) > len(section.documents)
    assert {r.code: r.rule for r in rules} == section.rules
    assert {r.code for r in rules} <= {c.section for c in chunks}
    assert all("{{" not in c.text for c in chunks)
    assert parse(section, frozen_clock.date()) == (chunks, rules)
    assert rank("illness", "Health", "Medical", "Certificate", 0.8) > 0
    assert rank("unrelated", "Health", "Medical", "Certificate", 0.001) == 0


def test_rejects_duplicate_documents_and_private_global_rules(frozen_clock):
    section = sample(frozen_clock)
    section.documents.append(section.documents[0])
    with pytest.raises(ValueError, match="Duplicate document"):
        parse(section, frozen_clock.date())
    section = sample(frozen_clock)
    section.documents = [
        s.replace("id: kbd_waivers", "id: kbd_waivers\nagency_scope: agy_mns") for s in section.documents
    ]
    with pytest.raises(ValueError, match="current global"):
        parse(section, frozen_clock.date())


async def test_fake_scopes_by_agency_and_half_open_date_range(frozen_clock):
    fake = FakeKnowledge(sample(frozen_clock))
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        assert (await fake.search("airspace closure waiver", k=1))[0].section == "waiver.force_majeure.airspace"
        assert (await fake.get_rule("refund.sla.days")).rule == {"days": 7}
        assert (await fake.search("refund", kind="policy", effective_at=date(2024, 12, 31)))[0].version == "v1"
        assert (await fake.search("refund", kind="policy", effective_at=date(2025, 1, 1)))[0].version == "v2"
        assert await fake.search("monsoon", kind="faq")
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]):
        assert not await fake.search("monsoon", kind="faq")
