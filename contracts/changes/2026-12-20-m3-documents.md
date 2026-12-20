# M3-12 · Uploaded evidence (#51)

The five document endpoints under `/api/v1/documents` implement §9.4. The generated OpenAPI and tool snapshots define the payloads.

- `POST /documents` accepts a multipart `file`. An agency upload defaults to the signed-in agency. The optional `ticket_id` query parameter attaches the document in a ticket message and supplies the agency for staff uploads. Staff attachments use an internal note. The ticket must be visible to the caller.
- `GET /documents/{document_id}` returns metadata. Adding `/content` downloads the original as an attachment. File bytes stay outside PostgreSQL under `OPSDESK_FILE_STORE_DIR`.
- `POST /documents/{document_id}/analyze` takes optional `booking_ref` and `issue_hint`. A booking must belong to the same agency as the file. An unchanged booking and hint reuse the latest result. New results emit `documents.document.analyzed`. Read the latest result with `GET /documents/{document_id}/analysis`.
- The agent tools `documents.analyze_document` and `documents.get_analysis` return serialized analysis fields with an uploaded-document source. The ticket slot reads existing message attachments. Session mode reads session document and message IDs. Session composition belongs to the assistant workspace.

The supported checks include travellers, flight, route, PNR, booking reference, dates, invoice total and waiver evidence type. Instruction-like text triggers a manual review signal and skips the model call. Detectors are heuristic. Uploaded evidence never authorizes execution. Review signals do not establish authenticity.

See the [document module](../../backend/opsdesk/documents/README.md) for setup, generation, model replay and limitations.

OpenAI Codex assisted with the implementation, tests and documentation.
