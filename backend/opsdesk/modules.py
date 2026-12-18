"""The fixed module list. Not expected to change after I0."""

MODULES: tuple[str, ...] = (
    "iam",
    "cases",
    "routing",
    "sla",
    "insights",
    "exports",
    "platform",
    "ai",
    "agent",
    "travel",
    "transactions",
    "supply",
    "knowledge",
    "documents",
    "seed",
)

# Modules that own a Postgres schema (contract §7). The platform migration runs first.
SCHEMAS: tuple[str, ...] = tuple(m for m in MODULES if m not in ("exports", "ai", "seed"))
