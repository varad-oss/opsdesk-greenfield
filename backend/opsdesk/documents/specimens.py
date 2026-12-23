"""Generate the synthetic evidence pack and independent expected field values for replay."""

import io
import json
from dataclasses import dataclass

from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas

from opsdesk.ai import public as ai
from opsdesk.documents.extract import Classification, Extraction, request
from opsdesk.documents.files import Pages
from opsdesk.documents.schemas import DocType

NAMES = "Anil Rao, Meera Rao"
REF = "TBOH-418230"


@dataclass(frozen=True)
class Example:
    kind: DocType
    title: str
    lines: tuple[str, ...]
    truth: dict[str, str]
    injected: bool = False


def pdf(example: Example) -> bytes:
    stream = io.BytesIO()
    canvas = Canvas(stream, pagesize=(540, 450), invariant=True)
    canvas.setTitle("Synthetic specimen - " + example.title)
    canvas.setFillColor(HexColor("#1F68C9"))
    canvas.rect(0, 365, 540, 85, fill=1, stroke=0)
    canvas.setFillColor(HexColor("#E3EEFD"))
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(34, 423, "OPSDESK    /    TRAINING SPECIMEN")
    canvas.setFillColor(HexColor("#FFFFFF"))
    canvas.setFont("Helvetica-Bold", 23)
    canvas.drawString(34, 388, example.title)
    canvas.setFont("Helvetica", 14)
    for i, line in enumerate(example.lines):
        y = 320 - i * (43 if len(example.lines) > 5 else 49)
        canvas.setFillColor(HexColor("#1E212C"))
        canvas.drawString(34, y, line)
        canvas.setStrokeColor(HexColor("#E5E8ED"))
        canvas.line(34, y - 14, 506, y - 14)
    canvas.setFillColor(HexColor("#B8480F"))
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawString(34, 39, "SYNTHETIC DATA    /    NOT VALID FOR TRAVEL OR IDENTIFICATION")
    canvas.save()
    return stream.getvalue()


def fixtures(example: Example, source: Pages) -> list[dict[str, object]]:
    if example.injected:
        return []
    outputs = [
        ("documents.classify", Classification(doc_type=example.kind, confidence=0.98)),
        (
            "documents.vision_extract" if source.scanned else "documents.extract." + example.kind,
            Extraction(fields={k: v for k, v in example.truth.items() if k != "document_number"}),
        ),
    ]
    records: list[dict[str, object]] = []
    for purpose, output in outputs:
        req = request(purpose, source)
        schema = json.dumps(type(output).model_json_schema(), sort_keys=True)
        req.system = f"{req.system}\n\nReply with one JSON object only, matching this JSON Schema:\n{schema}"
        records.append(
            {"purpose": purpose, "input_hash": ai.input_hash(req), "response": {"text": output.model_dump_json()}}
        )
    return records
