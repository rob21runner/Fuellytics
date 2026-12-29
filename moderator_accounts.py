"""Database-backed moderator credentials. No reusable cleartext stored."""
import hashlib
import hmac
import re
import secrets

from sqlalchemy import Column, DateTime, String, CheckConstraint
from db import Base

USERNAME_PATTERN = r"[a-z0-9][a-z0-9._-]{2,31}"
PBKDF2_ITERATIONS = 600_000


class ModeratorAccount(Base):
    __tablename__ = "moderator_account"

    id = Column(String(36), primary_key=True)
    username = Column(String(32), nullable=False, unique=True)
    password_hash = Column(String(160), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    created_by = Column(String(128), nullable=False)
    rotated_at = Column(DateTime(timezone=True))
    revoked_at = Column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("username = lower(username)", name="ck_moderator_username_lower"),
    )


def generated_password():
    return secrets.token_urlsafe(32)


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def check_password(password, encoded):
    if not isinstance(password, str) or len(password) > 256:
        return False
    try:
        algorithm, rounds, salt, digest = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or int(rounds) != PBKDF2_ITERATIONS:
            return False
        return hmac.compare_digest(
            hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(rounds)),
            bytes.fromhex(digest),
        )
    except (ValueError, TypeError, AttributeError):
        return False


def valid_username(username):
    return bool(re.fullmatch(USERNAME_PATTERN, username))
