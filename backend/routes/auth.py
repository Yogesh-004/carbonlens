"""Authentication endpoints (Phase 5): register, login, logout, me, claim.

Sessions use an HttpOnly cookie (or Bearer token for API clients); only
hashed tokens are stored server-side. Auth endpoints are rate-limited with a
simple in-process sliding window (single-process deployment assumption,
documented in the Phase 5 security report).
"""
from __future__ import annotations

import hmac
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, security
from ..database import get_db
from ..models.database_models import Business, User
from ..models.schemas import ClaimBusinessRequest, LoginRequest, RegisterRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])

_attempts: dict[str, list[float]] = defaultdict(list)


def _rate_limit(request: Request, email: str) -> None:
    key = f"{request.client.host if request.client else 'unknown'}:{email.strip().lower()}"
    now = time.monotonic()
    window = config.AUTH_RATE_LIMIT_WINDOW_SECONDS
    recent = [t for t in _attempts[key] if now - t < window]
    _attempts[key] = recent
    if len(recent) >= config.AUTH_RATE_LIMIT_ATTEMPTS:
        raise HTTPException(status_code=429, detail={
            "code": "rate_limited", "message": "Too many attempts. Wait a few minutes and try again."})
    recent.append(now)


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        config.SESSION_COOKIE_NAME,
        token,
        httponly=True,
        secure=config.COOKIE_SECURE,
        samesite=config.COOKIE_SAMESITE,
        max_age=config.SESSION_TTL_DAYS * 86400,
        path="/",
    )


def _user_payload(user: User) -> dict:
    return {"id": user.id, "email": user.email, "is_demo": bool(user.is_demo)}


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    _rate_limit(request, payload.email)
    email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(status_code=409, detail={
            "code": "email_taken", "message": "An account with this email already exists. Sign in instead."})
    user = User(email=email, password_hash=security.hash_password(payload.password), is_demo=False)
    db.add(user)
    db.commit()
    db.refresh(user)
    token = security.create_session(db, user)
    _set_session_cookie(response, token)
    return {"user": _user_payload(user), "auth_required": config.REQUIRE_AUTH}


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    _rate_limit(request, payload.email)
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not security.verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail={
            "code": "invalid_credentials", "message": "Invalid email or password."})
    token = security.create_session(db, user)
    _set_session_cookie(response, token)
    return {"user": _user_payload(user), "auth_required": config.REQUIRE_AUTH}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    security.delete_session(db, security._extract_token(request))
    response.delete_cookie(config.SESSION_COOKIE_NAME, path="/")
    return {"logged_out": True}


@router.get("/me")
def me(user: User | None = Depends(security.get_optional_user)):
    return {
        "auth_required": config.REQUIRE_AUTH,
        "authenticated": user is not None,
        "user": _user_payload(user) if user else None,
    }


@router.post("/claim-business")
def claim_business(
    payload: ClaimBusinessRequest,
    user: User | None = Depends(security.get_current_user),
    db: Session = Depends(get_db),
):
    if user is None:
        raise HTTPException(status_code=401, detail={
            "code": "authentication_required", "message": "Sign in to claim a business."})
    configured = config.CLAIM_CODE
    if not configured or not hmac.compare_digest(payload.claim_code, configured):
        raise HTTPException(status_code=403, detail={
            "code": "invalid_claim_code", "message": "This claim code is not valid."})
    business = db.get(Business, payload.business_id)
    if business is None or (business.owner_user_id is not None and business.owner_user_id != user.id):
        raise HTTPException(status_code=404, detail="Business not found.")
    if business.owner_user_id is None:
        business.owner_user_id = user.id
        db.commit()
    return {"business_id": business.id, "owner_user_id": user.id, "claimed": True}
