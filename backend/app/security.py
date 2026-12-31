from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher

from app.config import settings

password_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except Exception:
        return False


# Checked when an account does not exist, so the reply takes as long as for a real one.
_NO_ACCOUNT = password_hasher.hash("no such account")


def verify_nothing(password: str) -> None:
    verify_password(password, _NO_ACCOUNT)


def create_access_token(subject: UUID, tenant_id: UUID, roles: list[str]) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(subject),
        "tenant_id": str(tenant_id),
        "roles": roles,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "type": "access",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_customer_token(account_id: UUID) -> str:
    now = datetime.now(UTC)
    payload = {"sub": str(account_id), "iat": now, "exp": now + timedelta(minutes=settings.access_token_minutes),
               "type": "customer"}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])

