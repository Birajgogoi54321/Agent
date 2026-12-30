import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuditLog, Organization, ProviderConfig, User, UserSession, UserSettings


class CredentialEncryptionUnavailable(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, salt_hex, digest_hex = stored_hash.split("$", maxsplit=2)
        if algorithm != "scrypt":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_session(db: Session, user: User) -> tuple[str, datetime]:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)
    db.add(
        UserSession(
            id=hashlib.sha256(token.encode()).hexdigest(),
            user_id=user.id,
            expires_at=expires_at,
        )
    )
    db.commit()
    return token, expires_at


def get_session_user(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    row = db.scalar(
        select(UserSession).where(
            UserSession.id == token_hash,
            UserSession.expires_at > datetime.now(UTC),
        )
    )
    return row.user if row else None


def revoke_session(db: Session, token: str | None) -> None:
    if token:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = db.get(UserSession, token_hash)
        if row:
            db.delete(row)
            db.commit()


def _credential_cipher() -> Fernet:
    key = get_settings().credential_encryption_key
    if key is None:
        raise CredentialEncryptionUnavailable("Credential encryption is not configured")
    try:
        return Fernet(key.get_secret_value().encode())
    except (ValueError, TypeError) as exc:
        raise CredentialEncryptionUnavailable("Credential encryption key is invalid") from exc


def encrypt_credential(value: str) -> bytes:
    return _credential_cipher().encrypt(value.encode())


def decrypt_credential(value: bytes) -> str:
    try:
        return _credential_cipher().decrypt(value).decode()
    except (InvalidToken, UnicodeDecodeError) as exc:
        raise CredentialEncryptionUnavailable("Stored credential could not be decrypted") from exc


def create_personal_organization(db: Session, email: str) -> Organization:
    organization = Organization(name=f"{email.split('@', maxsplit=1)[0][:105]} workspace")
    db.add(organization)
    db.flush()
    return organization


def write_audit(
    db: Session,
    *,
    organization_id: int,
    actor_user_id: int,
    action: str,
    resource_type: str,
    resource_id: str | None,
) -> None:
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    )


def ensure_user_settings(db: Session, user: User) -> UserSettings:
    if user.settings is None:
        user.settings = UserSettings()
        db.flush()
    return user.settings

