"""Facade other modules may import (contract §14). All functions are async."""

from opsdesk.ai.embeddings import DIMS, Embedder, get_embedder
from opsdesk.ai.gateway import (
    PURPOSES,
    ChatMessage,
    MissingFixtureError,
    ModelGateway,
    ModelRequest,
    ModelResponse,
    ModelTier,
    RequestMetadata,
    ToolCall,
    ToolSchema,
    Usage,
    clear_failed_purposes,
    fail_purposes,
    get_gateway,
    input_hash,
)
from opsdesk.ai.intents import INTENTS, IntentSuggestion, suggest_intents
from opsdesk.ai.redact import redact
from opsdesk.ai.themes import ThemeAssignment, ThemeItem, extract_themes

__all__ = [
    "DIMS",
    "INTENTS",
    "PURPOSES",
    "ChatMessage",
    "Embedder",
    "IntentSuggestion",
    "MissingFixtureError",
    "ModelGateway",
    "ModelRequest",
    "ModelResponse",
    "ModelTier",
    "RequestMetadata",
    "ThemeAssignment",
    "ThemeItem",
    "ToolCall",
    "ToolSchema",
    "Usage",
    "clear_failed_purposes",
    "extract_themes",
    "fail_purposes",
    "get_embedder",
    "get_gateway",
    "input_hash",
    "redact",
    "suggest_intents",
]
