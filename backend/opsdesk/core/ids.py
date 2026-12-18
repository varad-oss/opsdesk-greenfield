"""Identifiers (contract §4.1)."""

import re

from ulid import ULID

PREFIXES = frozenset(
    """agy usr tkt msg tle esc rtd thm evt aud job ntf exp ses amsg run stp iss fnd rop crq hof
    qte opn cns apr pay rfd sup sdc sdm wvr kbd kbc pol doc dan bkg bki trv adv dsr fup bpl""".split()
)
ID_PATTERN = r"^[a-z]{2,4}_[0-9A-Za-z_]{3,40}$"
BOOKING_REF_PATTERN = r"^TBOH-\d{6}$"
TICKET_NUMBER_PATTERN = r"^OD-\d{5}$"
_ID_RE = re.compile(ID_PATTERN)


def new_id(prefix: str) -> str:
    if prefix not in PREFIXES:
        raise ValueError(f"unknown id prefix {prefix!r}; register it in the contract §4.1")
    return f"{prefix}_{ULID()}"


def is_id(value: str, prefix: str | None = None) -> bool:
    return bool(_ID_RE.match(value)) and (prefix is None or value.startswith(f"{prefix}_"))
