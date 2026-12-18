"""Shared helpers and runtime hooks for orchestrator nodes (zero LangGraph imports)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from opsdesk.agent.events import AgentStreamEvent
from opsdesk.core.money import Money


def deterministic_id(prefix: str, *parts: str) -> str:
    """Stable ID matching core.ids.ID_PATTERN derived from run/node/issue parts.

    Safe across LangGraph interrupt replays and crash retries.
    """
    digest = hashlib.sha256(":".join(parts).encode("utf-8")).hexdigest()[:24]
    return f"{prefix}_{digest}"


def format_inr(money: Money) -> str:
    """Format integer paise as Indian Rupee display text without floating-point math."""
    paise = money.amount_minor
    rupees, rem = divmod(abs(paise), 100)
    sign = "-" if paise < 0 else ""
    s = str(rupees)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted = ",".join(reversed(groups)) + "," + last3
    else:
        formatted = s
    if rem:
        return f"{sign}₹{formatted}.{rem:02d}"
    return f"{sign}₹{formatted}"


@dataclass(frozen=True)
class NodeHooks:
    """Callbacks injected by runtime.py so nodes stay free of LangGraph imports."""

    emit: Callable[[str, AgentStreamEvent], None]
    interrupt: Callable[[dict[str, Any]], Any]
