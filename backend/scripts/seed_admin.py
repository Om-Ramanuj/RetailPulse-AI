"""Seed default roles, retailer settings, and initial OWNER user."""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.deps import ROLE_OWNER, log_audit, seed_roles_and_settings
from app.core.security import hash_password
from app.models.entities import Role, User


def main() -> None:
    settings = get_settings()
    db = SessionLocal()
    try:
        seed_roles_and_settings(db)
        email = (settings.INITIAL_OWNER_EMAIL or "owner@retailpulse.local").lower().strip()
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            print(f"Owner user already exists: {email}")
            return

        password = settings.INITIAL_OWNER_PASSWORD
        if not password or "CHANGE_ME" in password:
            password = os.environ.get("RETAILPULSE_ADMIN_PASSWORD", "")
        if not password:
            print(
                "No INITIAL_OWNER_PASSWORD configured in .env.\n"
                "Set INITIAL_OWNER_PASSWORD in backend/.env and re-run, "
                "or create the first Owner via the web app's first-run setup screen."
            )
            return

        owner_role = db.query(Role).filter(Role.name == ROLE_OWNER).first()
        if not owner_role:
            raise RuntimeError("OWNER role not seeded.")

        user = User(
            email=email,
            full_name=settings.INITIAL_OWNER_NAME or "Store Owner",
            password_hash=hash_password(password),
            role_id=owner_role.id,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        log_audit(db, user, "seed_owner", "user", str(user.id))
        print(f"Created OWNER account: {email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
