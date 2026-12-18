"""Theme extraction (contract §14). I0 baseline: one theme per intent, reusing an existing label that names it."""

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from opsdesk.ai.intents import INTENTS


class ThemeItem(BaseModel):
    ticket_id: str
    title: str
    description: str = ""
    intent_code: str | None = None


class ThemeAssignment(BaseModel):
    ticket_id: str
    theme_label: str
    confidence: float


def _label(theme: Any) -> str:
    """Existing themes come as insights.Theme models or dicts; only the label matters here."""
    value = theme.get("label") if isinstance(theme, Mapping) else getattr(theme, "label", None)
    return str(value or "")


async def extract_themes(
    items: Sequence[ThemeItem | Mapping[str, Any]], existing: Sequence[Any] = ()
) -> list[ThemeAssignment]:
    known = {_label(t).casefold(): _label(t) for t in existing if _label(t)}
    out: list[ThemeAssignment] = []
    for raw in items:
        item = raw if isinstance(raw, ThemeItem) else ThemeItem.model_validate(raw)
        code = item.intent_code if item.intent_code in INTENTS else "other"
        label = INTENTS[code][0]
        out.append(
            ThemeAssignment(ticket_id=item.ticket_id, theme_label=known.get(label.casefold(), label), confidence=0.5)
        )
    return out
