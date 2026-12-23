import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


def _build_fernet(secret_key: str) -> Fernet:
    raw = secret_key.strip().encode("utf-8")
    try:
        return Fernet(raw)
    except Exception:
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw).digest())
        return Fernet(derived)


def get_fernet() -> Fernet:
    settings = get_settings()
    return _build_fernet(settings.ilearner_secret_key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a sensitive API key for storage in SQLite."""
    cleaned = plaintext.strip()
    if not cleaned:
        raise ValueError("Cannot encrypt an empty secret.")
    return get_fernet().encrypt(cleaned.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a stored API key ciphertext."""
    try:
        return get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Stored credential could not be decrypted with current ILEARNER_SECRET_KEY.") from exc


def mask_secret(plaintext: str | None) -> str | None:
    """Return a non-sensitive masked display suffix like '...a9X2'."""
    if not plaintext:
        return None
    stripped = plaintext.strip()
    if len(stripped) <= 4:
        return "****"
    return f"...{stripped[-4:]}"


def mask_secret_with_prefix(plaintext: str | None) -> str | None:
    """Return a masked display string showing prefix + suffix like 'AIzaSy...4x9A'."""
    if not plaintext:
        return None
    stripped = plaintext.strip()
    if len(stripped) < 14:
        return mask_secret(stripped)
    return f"{stripped[:6]}...{stripped[-4:]}"
