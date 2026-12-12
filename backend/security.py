"""Authentication, sessions and business-ownership enforcement (Phase 5).

Design choices
--------------
- Passwords: PBKDF2-HMAC-SHA256 (hashlib, 600k iterations, per-password salt).
  No plaintext passwords are ever stored.
- Sessions: opaque random tokens; only their SHA-256 hashes are stored.
  Delivered as an HttpOnly cookie (never localStorage) or Bearer token.
- Modes: local/test mode (CARBONLENS_REQUIRE_AUTH=false, the default outside
  production) keeps the exact pre-Phase-5 anonymous behaviour. Production
  mode forces authentication (enforced at config validation/startup).
- Ownership failures return a uniform 404 so existence of other businesses
  is not disclosed. Legacy businesses (owner_user_id NULL) are invisible to
  authenticated users until claimed with the operator claim code — existing
  demo data is never exposed to every new registrant.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models.database_models import Activity, AuthSession, Business, Document, Passport, User

_PBKDF2_ITERATIONS = 600_000
_DUMMY_HASH = None  # computed lazily to keep timing comparable on unknown emails


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        _PBKDF2_ITERATIONS,
        base64.b64encode(salt).decode(),
        base64.b64encode(digest).decode(),
    )


def verify_password(password: str, stored: str | None) -> bool:
    global _DUMMY_HASH
    if not stored:
        if _DUMMY_HASH is None:
            _DUMMY_HASH = hash_password("dummy-password-for-timing")
        stored = _DUMMY_HASH
    try:
        algorithm, iterations, salt_b64, digest_b64 = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        expected = base64.b64decode(digest_b64)
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(salt_b64), int(iterations)
        )
        return hmac.compare_digest(candidate, expected)
    except (ValueError, TypeError):
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_naive() -> datetime:
    """UTC wall time for DateTime columns without a timezone.

    PostgreSQL converts an aware datetime to the database session timezone
    before dropping tzinfo, so storing an aware UTC value would silently shift
    the session TTL by the server's UTC offset. Storing naive UTC and treating
    it as UTC on read keeps the TTL exact on SQLite and PostgreSQL.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(
        user_id=user.id,
        token_hash=_hash_token(token),
        expires_at=_utc_naive() + timedelta(days=max(1, config.SESSION_TTL_DAYS)),
    ))
    db.commit()
    return token


def delete_session(db: Session, token: str | None) -> None:
    if not token:
        return
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
    if row is not None:
        db.delete(row)
        db.commit()


def _extract_token(request: Request) -> str | None:
    cookie = request.cookies.get(config.SESSION_COOKIE_NAME)
    if cookie:
        return cookie
    authorization = request.headers.get("Authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def resolve_user(db: Session, token: str | None) -> User | None:
    """User for a session token, or None (unknown/expired tokens are purged)."""
    if not token:
        return None
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
    if row is None:
        return None
    expires = row.expires_at
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= _now():
            db.delete(row)
            db.commit()
            return None
    return db.get(User, row.user_id)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Resolve the caller. Raises 401 only when auth is required (production)."""
    user = resolve_user(db, _extract_token(request))
    if user is None and config.REQUIRE_AUTH:
        raise HTTPException(
            status_code=401,
            detail={"code": "authentication_required", "message": "Sign in to continue."},
        )
    return user


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """Never raises; used by /api/auth/me so the frontend can probe state."""
    return resolve_user(db, _extract_token(request))


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Business not found.")


def assert_business_access(db: Session, user: User | None, business_id: int | None) -> Business | None:
    """Return the business if the caller may access it, else uniform 404.

    Anonymous local mode (user is None because auth is disabled) preserves the
    pre-Phase-5 behaviour: existence is still checked by callers where needed,
    but no ownership restriction applies.
    """
    if business_id is None:
        return None
    row = db.get(Business, business_id)
    if row is None:
        raise _not_found()
    if user is not None and row.owner_user_id != user.id:
        raise _not_found()
    return row


def assert_document_access(db: Session, user: User | None, document: Document | None) -> Document:
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if user is not None:
        assert_business_access(db, user, document.business_id)
    return document


def assert_activity_access(db: Session, user: User | None, activity: Activity | None) -> Activity:
    if activity is None:
        raise HTTPException(status_code=404, detail="Activity not found.")
    if user is not None:
        assert_business_access(db, user, activity.business_id)
    return activity


def assert_passport_access(db: Session, user: User | None, passport: Passport | None) -> Passport:
    if passport is None:
        raise HTTPException(status_code=404, detail="Passport not found.")
    if user is not None and passport.business_id is not None:
        assert_business_access(db, user, passport.business_id)
    elif user is not None and passport.business_id is None:
        raise _not_found()
    return passport


def visible_business_ids(db: Session, user: User | None) -> set[int] | None:
    """None = unrestricted (anonymous local mode); else the caller's businesses."""
    if user is None:
        return None
    return set(db.scalars(
        select(Business.id).where(Business.owner_user_id == user.id)).all())
