"""documents event contracts (§10.2)."""

from opsdesk.core.events import EventPayload, Handler


class DocumentAnalyzed(EventPayload):
    event_type = "documents.document.analyzed"
    document_id: str
    analysis_id: str
    doc_type: str
    discrepancy_count: int


EVENTS: list[type[EventPayload]] = [DocumentAnalyzed]
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
