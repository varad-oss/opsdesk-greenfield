"""Lexical in-memory fake with the same scope and business-date filters."""

from datetime import date, datetime

from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.time import now
from opsdesk.core.types import SourceRef
from opsdesk.knowledge.catalog import KnowledgeSection, parse
from opsdesk.knowledge.public import business_date, rank, words
from opsdesk.knowledge.schemas import KbHit, Kind, PolicyRule


class FakeKnowledge:
    def __init__(self, section: KnowledgeSection) -> None:
        self.chunks, rules = parse(section, now().date())
        self.rules = {r.code: r for r in rules}

    async def get_rule(self, code: str) -> PolicyRule:
        tenancy.current()
        if code not in self.rules:
            raise not_found("policy rule")
        return self.rules[code].model_copy(deep=True)

    async def search(
        self, query: str, kind: Kind | None = None, effective_at: date | datetime | None = None, k: int = 6
    ) -> list[KbHit]:
        ctx = tenancy.current()
        if not 1 <= k <= 50 or len(query) > 500 or not words(query):
            raise ProblemError("validation_failed")
        day = business_date(effective_at)
        hits = []
        for c in self.chunks:
            d = c.document
            if not ctx.is_staff and d.agency_scope not in (None, ctx.agency_id):
                continue
            if kind not in (None, d.kind) or day < d.effective_from or (d.effective_to and day >= d.effective_to):
                continue
            score = rank(query, d.title, c.section, c.text, 0)
            if score:
                hits.append(
                    KbHit(
                        chunk_id=c.id,
                        document_id=d.id,
                        title=d.title,
                        section=c.section,
                        text=c.text,
                        score=score,
                        version=d.version,
                        effective_from=d.effective_from,
                        source=SourceRef(
                            kind="policy_kb",
                            ref=c.section,
                            label=f"{d.source_label} · {d.version} · effective {d.effective_from}",
                            as_of=now(),
                        ),
                    )
                )
        return sorted(hits, key=lambda h: (-h.score, h.chunk_id))[:k]
