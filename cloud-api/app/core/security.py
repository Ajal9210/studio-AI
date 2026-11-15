from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
import secrets
import hashlib

_password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)

def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Parol kamida 12 belgidan iborat bo‘lishi kerak.")
    if len(password) > 256:
        raise ValueError("Parol juda uzun.")
    return _password_hasher.hash(password)

def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False

def new_opaque_token() -> str:
    return secrets.token_urlsafe(48)

def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
