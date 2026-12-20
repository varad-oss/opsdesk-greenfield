"""Parse the trusted scenario Markdown into sections and global machine-readable rules."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

import yaml
from pydantic import BaseModel, Field

from opsdesk.knowledge.schemas import KbDocument, PolicyRule


class KnowledgeSection(BaseModel):
    documents: list[str] = Field(default_factory=list)
    rules: dict[str, dict[str, Any]] = Field(default_factory=dict)


@dataclass(frozen=True)
class Chunk:
    document: KbDocument
    id: str
    section: str
    text: str

    def for_embedding(self) -> str:
        return f"{self.document.title} {self.section.replace('.', ' ').replace('_', ' ')} {self.text}"


def parse(section: KnowledgeSection, as_of: date) -> tuple[list[Chunk], list[PolicyRule]]:
    chunks: list[Chunk] = []
    rules: dict[str, PolicyRule] = {}
    seen: set[str] = set()
    for markdown in section.documents:
        parts = re.split(r"^---[ \t]*$", markdown.replace("\r\n", "\n"), maxsplit=2, flags=re.MULTILINE)
        if len(parts) != 3 or parts[0].strip():
            raise ValueError("A knowledge document must start with YAML metadata.")
        doc = KbDocument.model_validate(yaml.safe_load(parts[1]))
        if doc.id in seen:
            raise ValueError(f"Duplicate document {doc.id}")
        seen.add(doc.id)
        sections = re.split(r"^##[ \t]+(.+)$", parts[2], flags=re.MULTILINE)
        if sections[0].strip() or len(sections) < 3:
            raise ValueError(f"Expected level-two headings in {doc.id}")
        for index, (heading, body) in enumerate(zip(sections[1::2], sections[2::2], strict=True), 1):
            heading = heading.strip()
            if not heading or not body.strip():
                raise ValueError(f"Empty section in {doc.id}")
            values = section.rules.get(heading)
            if values is not None:
                if (
                    doc.agency_scope
                    or heading in rules
                    or doc.effective_from > as_of
                    or (doc.effective_to and doc.effective_to <= as_of)
                ):
                    raise ValueError(f"Expected one current global section for {heading}")
                for name, value in values.items():
                    body = body.replace("{{" + name + "}}", str(value))
                rules[heading] = PolicyRule(
                    id="pol_" + heading.replace(".", "_"),
                    code=heading,
                    version=doc.version,
                    effective_from=doc.effective_from,
                    description=body.strip().splitlines()[0],
                    rule=values,
                )
            if "{{" in body:
                raise ValueError(f"Missing rule value for {heading}")
            chunks.append(Chunk(doc, f"kbc_{doc.id[4:]}_{index}", heading, body.strip()))
    if missing := section.rules.keys() - rules.keys():
        raise ValueError(f"Missing policy sections: {sorted(missing)}")
    return chunks, list(rules.values())
