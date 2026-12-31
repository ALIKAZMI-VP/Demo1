"""Encrypts the secrets salons save, so a copy of the database alone does not reveal them."""
import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings


def _box() -> Fernet:
    source = (settings.data_key or settings.jwt_secret).encode()
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"salonsphere saved secrets").derive(source)
    return Fernet(base64.urlsafe_b64encode(key))


def seal(text: str) -> str:
    return _box().encrypt(text.encode()).decode()


def unseal(sealed: str) -> str | None:
    """None when DATA_KEY (or JWT_SECRET) was changed after saving."""
    try:
        return _box().decrypt(sealed.encode()).decode()
    except InvalidToken:
        return None
