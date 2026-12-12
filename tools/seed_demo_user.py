"""Create (idempotently) the explicitly-labelled demo account.

Preparation only: this script NEVER runs automatically. An operator runs it
once against the intended database with a password supplied via the
DEMO_USER_PASSWORD environment variable (no default secret in code):

  DEMO_USER_EMAIL=demo@carbonlens.local DEMO_USER_PASSWORD=<chosen> \
  python -m tools.seed_demo_user [--business-name "Demo Knits"]

Creates/verifies one user flagged is_demo and, optionally, one business owned
by that user named "DEMO <name>". Safe to re-run: existing account/business
are reused, never duplicated or reassigned.
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import select

from backend.database import SessionLocal, engine
from backend.migrations import ensure_schema
from backend.models.database_models import Business, User
from backend.security import hash_password


def seed_demo_user(email: str, password: str, business_name: str | None = None) -> tuple[User, Business | None]:
    if len(password) < 8:
        raise SystemExit("DEMO_USER_PASSWORD must be at least 8 characters.")
    ensure_schema(engine)
    email = email.strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash=hash_password(password), is_demo=True)
            db.add(user)
            db.flush()
        business = None
        if business_name:
            name = business_name if business_name.startswith("DEMO ") else f"DEMO {business_name}"
            business = db.scalar(select(Business).where(
                Business.owner_user_id == user.id, Business.name == name))
            if business is None:
                business = Business(
                    name=name, sector="Textile", manufacturing_process="knitting",
                    location="Demo location (synthetic)", production_unit="kg",
                    owner_user_id=user.id)
                db.add(business)
                db.flush()
        db.commit()
        db.refresh(user)
        if business is not None:
            db.refresh(business)
        return user, business


def main() -> int:
    email = os.getenv("DEMO_USER_EMAIL", "demo@carbonlens.local")
    password = os.getenv("DEMO_USER_PASSWORD", "")
    if not password:
        print("Set DEMO_USER_PASSWORD to a chosen demo password first (no default exists).", file=sys.stderr)
        return 2
    name = os.getenv("DEMO_BUSINESS_NAME", "Demo Knits")
    user, business = seed_demo_user(email, password, name)
    print(f"Demo user ready: {user.email} (id={user.id}, is_demo={bool(user.is_demo)})")
    if business is not None:
        print(f"Demo business ready: {business.name} (id={business.id}, owner_user_id={business.owner_user_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
