"""Passwords and access tokens (contract §5.2)."""

import uuid
from datetime import datetime, timedelta
from typing import cast, get_args

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError
from opsdesk.core.tenancy import Principal, Role
from opsdesk.core.time import now

_hasher = PasswordHasher()
_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(principal: Principal) -> tuple[str, datetime]:
    if principal.user_id is None or principal.role == "system":
        raise ValueError("tokens are issued to users only")
    issued_at = now()
    expires_at = issued_at + timedelta(minutes=get_settings().jwt_ttl_minutes)
    claims = {
        "sub": principal.user_id,
        "role": principal.role,
        "agency_id": principal.agency_id,
        "supplier_id": principal.supplier_id,
        "region": principal.region,
        "name": principal.display_name,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, get_settings().jwt_secret, algorithm=_ALGORITHM), expires_at


def decode_access_token(token: str) -> Principal:
    rejected = ProblemError("unauthenticated", detail="The access token is missing, invalid or expired.")
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=[_ALGORITHM],
            # Expiry is checked below against core.time so a frozen clock applies to tokens too.
            options={"require": ["sub", "role", "exp"], "verify_exp": False, "verify_iat": False},
        )
    except jwt.PyJWTError as exc:
        raise rejected from exc
    if int(claims["exp"]) <= now().timestamp():
        raise rejected
    role = claims["role"]
    if role not in get_args(Role) or role == "system":
        raise rejected
    if (role == "agency_user" and not claims.get("agency_id")) or (
        role == "supplier" and not claims.get("supplier_id")
    ):
        raise rejected
    return Principal(
        user_id=claims["sub"],
        role=cast(Role, role),
        agency_id=claims.get("agency_id"),
        supplier_id=claims.get("supplier_id"),
        region=claims.get("region"),
        display_name=claims.get("name") or claims["sub"],
    )
