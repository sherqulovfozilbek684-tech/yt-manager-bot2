from cryptography.fernet import Fernet

from .config import get_settings


def _f() -> Fernet:
    return Fernet(get_settings().encryption_key.encode())


def encrypt(text: str) -> str:
    return _f().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    return _f().decrypt(token.encode()).decode()
