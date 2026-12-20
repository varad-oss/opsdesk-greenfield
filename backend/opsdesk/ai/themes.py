"""Theme extraction (contract §14).

M1-19: embed tickets (title + description), cluster by cosine similarity, name clusters via
ModelGateway (`themes.extract`) with deterministic fallback, and reuse existing theme labels
when lexically or semantically similar.
"""

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

from opsdesk.ai.embeddings import cosine, get_embedder, tokens
from opsdesk.ai.gateway import ChatMessage, MissingFixtureError, ModelRequest, get_gateway
from opsdesk.ai.intents import INTENTS, _knn_suggest
from opsdesk.ai.redact import redact
from opsdesk.core.errors import ProblemError


@dataclass(frozen=True)
class _Thresholds:
    cluster_same_intent: float
    cluster_untagged: float
    cluster_cross_intent: float
    existing_reuse: float
    existing_reuse_soft: float


# Hash embeddings put unrelated pairs near 0.0-0.45, while dense semantic embeddings
# (fastembed / BAAI/bge-small-en-v1.5) compress unrelated travel-domain labels into 0.50-0.72.
_HASH_THRESHOLDS = _Thresholds(
    cluster_same_intent=0.15,
    cluster_untagged=0.40,
    cluster_cross_intent=0.72,
    existing_reuse=0.58,
    existing_reuse_soft=0.50,
)
_SEMANTIC_THRESHOLDS = _Thresholds(
    cluster_same_intent=0.55,
    cluster_untagged=0.78,
    cluster_cross_intent=0.95,
    existing_reuse=0.85,
    existing_reuse_soft=0.85,
)


def _thresholds_for(embedder_name: str) -> _Thresholds:
    if embedder_name == "hash" or embedder_name.endswith("-hash"):
        return _HASH_THRESHOLDS
    return _SEMANTIC_THRESHOLDS


_LLM_CLUSTER_BATCH_SIZE = 15

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "booking",
        "by",
        "can",
        "check",
        "client",
        "clients",
        "for",
        "from",
        "guest",
        "guests",
        "has",
        "have",
        "hello",
        "hi",
        "hotel",
        "in",
        "is",
        "it",
        "my",
        "need",
        "not",
        "of",
        "on",
        "or",
        "our",
        "please",
        "stay",
        "still",
        "that",
        "the",
        "their",
        "this",
        "ticket",
        "to",
        "traveller",
        "travellers",
        "was",
        "we",
        "were",
        "with",
        "you",
    }
)


class ThemeItem(BaseModel):
    ticket_id: str
    title: str
    description: str = ""
    intent_code: str | None = None


class ThemeAssignment(BaseModel):
    ticket_id: str
    theme_label: str
    confidence: float


class _LLMClusterTheme(BaseModel):
    cluster_id: int
    theme_label: str
    confidence: float = Field(ge=0.0, le=1.0)


class _LLMThemesOutput(BaseModel):
    clusters: list[_LLMClusterTheme]


@dataclass
class _Cluster:
    cluster_id: int
    indices: list[int] = field(default_factory=list)
    vec_sum: list[float] = field(default_factory=list)
    centroid: list[float] = field(default_factory=list)
    intent_codes: Counter[str] = field(default_factory=Counter)

    def add(self, idx: int, vec: list[float], intent_code: str | None) -> None:
        self.indices.append(idx)
        if not self.vec_sum:
            self.vec_sum = list(vec)
        else:
            self.vec_sum = [a + b for a, b in zip(self.vec_sum, vec, strict=True)]
        norm = math.sqrt(sum(v * v for v in self.vec_sum)) or 1.0
        self.centroid = [v / norm for v in self.vec_sum]
        if intent_code and intent_code in INTENTS:
            self.intent_codes[intent_code] += 1

    @property
    def dominant_intent(self) -> str | None:
        non_other = [(c, n) for c, n in self.intent_codes.items() if c != "other"]
        if not non_other:
            return "other" if self.intent_codes.get("other") else None
        non_other.sort(key=lambda pair: (-pair[1], pair[0]))
        return non_other[0][0]


def _label(theme: Any) -> str:
    """Existing themes come as insights.Theme models or dicts; only the label matters here."""
    value = theme.get("label") if isinstance(theme, Mapping) else getattr(theme, "label", None)
    return str(value or "").strip()


def _valid_intent(code: str | None) -> str | None:
    if code and code in INTENTS:
        return code
    return None


def _item_embed_text(item: ThemeItem) -> str:
    parts = [item.title.strip(), item.description.strip()]
    code = _valid_intent(item.intent_code)
    if code and code != "other":
        parts.append(INTENTS[code][0])
    return " ".join(p for p in parts if p) or item.title or "other"


def _content_tokens(text: str) -> list[str]:
    return [t for t in tokens(text) if len(t) > 2 and t not in _STOPWORDS]


def _stem(word: str) -> str:
    for suffix in ("ings", "ing", "ies", "ied", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _token_similarity(a: str, b: str) -> float:
    sa = {_stem(t) for t in tokens(a) if len(t) > 1}
    sb = {_stem(t) for t in tokens(b) if len(t) > 1}
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    union = len(sa | sb)
    return inter / union if union else 0.0


def _cluster_items(
    items: list[ThemeItem],
    vecs: list[list[float]],
    thresholds: _Thresholds = _HASH_THRESHOLDS,
) -> list[_Cluster]:
    """Greedy centroid cosine-similarity clustering with intent-coherence thresholds."""
    clusters: list[_Cluster] = []
    for idx, (item, vec) in enumerate(zip(items, vecs, strict=True)):
        item_intent = _valid_intent(item.intent_code)
        best_cluster: _Cluster | None = None
        best_sim = -1.0

        for cluster in clusters:
            sim = cosine(vec, cluster.centroid)
            dom = cluster.dominant_intent
            if item_intent and item_intent != "other" and dom and dom != "other":
                threshold = thresholds.cluster_same_intent if item_intent == dom else thresholds.cluster_cross_intent
            elif item_intent == "other" and dom and dom != "other":
                threshold = thresholds.cluster_cross_intent
            elif item_intent and item_intent != "other" and dom == "other":
                threshold = thresholds.cluster_cross_intent
            else:
                threshold = thresholds.cluster_untagged

            if sim >= threshold and sim > best_sim:
                best_sim = sim
                best_cluster = cluster

        if best_cluster is None:
            cluster = _Cluster(cluster_id=len(clusters))
            cluster.add(idx, vec, item_intent)
            clusters.append(cluster)
        else:
            best_cluster.add(idx, vec, item_intent)
    return clusters


def _is_trivial_other(cluster: _Cluster, items: list[ThemeItem]) -> bool:
    """True when a cluster has no valid non-'other' intent and fewer than 2 salient content tokens."""
    if cluster.dominant_intent not in (None, "other"):
        return False
    salient = [t for i in cluster.indices for t in _content_tokens(f"{items[i].title} {items[i].description}")]
    return len(salient) < 2


def _clean_theme_label(raw: str) -> str:
    cleaned = " ".join(raw.split()).strip(" \"'`.,;:-")
    return cleaned[:80].strip()


async def _llm_name_clusters(
    clusters: list[_Cluster],
    items: list[ThemeItem],
    existing_labels: list[str],
) -> dict[int, tuple[str, float]]:
    """Name non-trivial clusters in bounded structured batches (`themes.extract`); returns partial/empty on fallback."""
    if not clusters:
        return {}
    existing_line = ", ".join(repr(lbl) for lbl in existing_labels) if existing_labels else "(none)"
    named: dict[int, tuple[str, float]] = {}

    for start in range(0, len(clusters), _LLM_CLUSTER_BATCH_SIZE):
        batch = clusters[start : start + _LLM_CLUSTER_BATCH_SIZE]
        cluster_blocks: list[str] = []
        for cluster in batch:
            samples = [
                f"- {redact(items[i].title.strip())}"
                + (f": {redact(items[i].description.strip()[:140])}" if items[i].description.strip() else "")
                for i in cluster.indices[:5]
            ]
            intent_hint = f" (dominant_intent={cluster.dominant_intent})" if cluster.dominant_intent else ""
            cluster_blocks.append(
                f"Cluster {cluster.cluster_id}{intent_hint} ({len(cluster.indices)} tickets):\n" + "\n".join(samples)
            )

        req = ModelRequest(
            purpose="themes.extract",
            tier="fast",
            system=(
                "You name clusters of B2B travel operations support tickets as concise operational themes (2-4 words). "
                "Reuse an existing theme label verbatim whenever a cluster describes the same or related issue. "
                "Use 'Other' only if a cluster has no coherent operational theme."
            ),
            messages=[
                ChatMessage(
                    role="user",
                    content=(
                        f"Existing theme labels: {existing_line}\n\nClusters to name:\n\n" + "\n\n".join(cluster_blocks)
                    ),
                )
            ],
            max_tokens=1024,
            temperature=0.0,
        )
        try:
            out = await get_gateway().structured(req, _LLMThemesOutput)
        except (MissingFixtureError, ProblemError):
            break

        valid_ids = {c.cluster_id for c in batch}
        for entry in out.clusters:
            label = _clean_theme_label(entry.theme_label)
            if entry.cluster_id in valid_ids and label:
                named[entry.cluster_id] = (
                    label,
                    round(max(0.3, min(0.95, float(entry.confidence))), 2),
                )
    return named


async def _fallback_cluster_label(cluster: _Cluster, items: list[ThemeItem]) -> tuple[str, float, bool]:
    """Deterministic label when LLM is unavailable. Returns (label, confidence, from_explicit_intent)."""
    dom = cluster.dominant_intent
    if dom and dom != "other":
        return INTENTS[dom][0], 0.72, True

    # Untagged cluster (intent_code is None): infer via kNN or salient shared keywords.
    combined = " ".join(f"{items[i].title} {items[i].description}" for i in cluster.indices[:8]).strip()
    if combined:
        suggestions = await _knn_suggest(combined, limit=1)
        if suggestions and suggestions[0].code != "other" and suggestions[0].confidence >= 0.45:
            return INTENTS[suggestions[0].code][0], round(min(0.85, max(0.50, suggestions[0].confidence)), 2), False

    if len(cluster.indices) >= 2:
        counts = Counter(
            t for i in cluster.indices for t in _content_tokens(f"{items[i].title} {items[i].description}")
        )
        top_words = [word for word, count in counts.most_common(3) if count >= 2]
        if top_words:
            return " ".join(top_words).capitalize(), 0.55, False

    return "Other", 0.35, False


def _match_existing_label(
    proposed: str,
    proposed_vec: list[float],
    cluster_centroid: list[float],
    cluster_text: str,
    known_by_casefold: dict[str, str],
    existing_labels: list[str],
    existing_vecs: list[list[float]],
    soft: bool,
    thresholds: _Thresholds = _HASH_THRESHOLDS,
) -> str:
    """Reuse an existing theme label if it matches lexically or semantically."""
    if not proposed or proposed.casefold() == "other":
        return "Other"
    exact = known_by_casefold.get(proposed.casefold())
    if exact:
        return exact
    if not existing_labels:
        return proposed

    proposed_stems = {_stem(t) for t in tokens(proposed) if len(t) > 1 and t not in _STOPWORDS}
    combined_stems = {_stem(t) for t in tokens(f"{proposed} {cluster_text}") if len(t) > 1}
    threshold = thresholds.existing_reuse_soft if soft else thresholds.existing_reuse
    best_label = proposed
    best_score = 0.0
    for existing_label, existing_vec in zip(existing_labels, existing_vecs, strict=True):
        label_cos = cosine(proposed_vec, existing_vec) if proposed_vec else 0.0
        tok_sim = _token_similarity(proposed, existing_label)
        centroid_cos = cosine(cluster_centroid, existing_vec) if soft else 0.0
        coverage = 0.0
        if soft:
            existing_toks = [t for t in tokens(existing_label) if len(t) > 1]
            existing_stems = {_stem(t) for t in existing_toks}
            if len(existing_stems) >= 2 and existing_stems <= combined_stems:
                coverage = max(0.75, threshold + 0.01)
            elif (
                len(existing_stems) == 1
                and len(proposed_stems) <= 2
                and len(existing_toks[0]) >= 6
                and existing_toks[0] not in _STOPWORDS
                and existing_stems <= proposed_stems
            ):
                coverage = max(0.65, threshold)
        score = max(label_cos, tok_sim, centroid_cos * 0.85, coverage)
        if score >= threshold and score > best_score:
            best_score = score
            best_label = existing_label
    return best_label


async def extract_themes(
    items: Sequence[ThemeItem | Mapping[str, Any]], existing: Sequence[Any] = ()
) -> list[ThemeAssignment]:
    if not items:
        return []

    parsed = [raw if isinstance(raw, ThemeItem) else ThemeItem.model_validate(raw) for raw in items]
    known_by_casefold: dict[str, str] = {}
    existing_labels: list[str] = []
    for raw_theme in existing:
        lbl = _label(raw_theme)
        if lbl and lbl.casefold() not in known_by_casefold:
            known_by_casefold[lbl.casefold()] = lbl
            existing_labels.append(lbl)

    embedder = get_embedder()
    thresholds = _thresholds_for(embedder.name)
    item_vecs = await embedder.embed([_item_embed_text(item) for item in parsed])
    existing_vecs = await embedder.embed(existing_labels) if existing_labels else []

    clusters = _cluster_items(parsed, item_vecs, thresholds)
    nameable = [c for c in clusters if not _is_trivial_other(c, parsed)]
    llm_names = await _llm_name_clusters(nameable, parsed, existing_labels)

    # Resolve proposed labels first, then batch-embed all proposed labels in one call.
    proposals: dict[int, tuple[str, float, bool]] = {}
    for cluster in clusters:
        if _is_trivial_other(cluster, parsed):
            proposals[cluster.cluster_id] = ("Other", 0.35, False)
        elif cluster.cluster_id in llm_names:
            proposed, base_conf = llm_names[cluster.cluster_id]
            proposals[cluster.cluster_id] = (proposed, base_conf, True)
        else:
            proposed, base_conf, from_explicit_intent = await _fallback_cluster_label(cluster, parsed)
            proposals[cluster.cluster_id] = (proposed, base_conf, not from_explicit_intent)

    proposed_vecs: dict[int, list[float]] = {}
    if existing_labels:
        to_embed = [(cid, label) for cid, (label, _, _) in proposals.items() if label and label.casefold() != "other"]
        if to_embed:
            vecs = await embedder.embed([label for _, label in to_embed])
            for (cid, _), vec in zip(to_embed, vecs, strict=True):
                proposed_vecs[cid] = vec

    assignments: list[ThemeAssignment | None] = [None] * len(parsed)
    for cluster in clusters:
        proposed, base_conf, soft = proposals[cluster.cluster_id]
        if not proposed or proposed.casefold() == "other":
            final_label = "Other"
        else:
            cluster_text = " ".join(f"{parsed[i].title} {parsed[i].description}" for i in cluster.indices[:8])
            final_label = _match_existing_label(
                proposed,
                proposed_vecs.get(cluster.cluster_id, []),
                cluster.centroid,
                cluster_text,
                known_by_casefold,
                existing_labels,
                existing_vecs,
                soft=soft,
                thresholds=thresholds,
            )

        for idx in cluster.indices:
            cohesion = max(0.0, cosine(item_vecs[idx], cluster.centroid))
            conf = round(max(0.30, min(0.95, 0.70 * base_conf + 0.30 * cohesion)), 2)
            if final_label == "Other":
                conf = min(conf, 0.45)
            assignments[idx] = ThemeAssignment(
                ticket_id=parsed[idx].ticket_id,
                theme_label=final_label,
                confidence=conf,
            )

    return [a for a in assignments if a is not None]
