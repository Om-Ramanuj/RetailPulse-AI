from __future__ import annotations

from typing import Callable, Optional, Sequence

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.entities import AuditLog, Role, User

bearer_scheme = HTTPBearer(auto_error=False)

ROLE_OWNER = "OWNER"
ROLE_MANAGER = "MANAGER"
ROLE_FINANCE = "FINANCE"
ALL_ROLES = (ROLE_OWNER, ROLE_MANAGER, ROLE_FINANCE)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_access_token(credentials.credentials)
        sub = payload.get("sub")
        if not sub:
            raise ValueError("Missing subject")
        user_id = int(sub)
    except (jwt.PyJWTError, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or deactivated.",
        )
    return user


def require_roles(allowed_roles: Sequence[str]) -> Callable[[User], User]:
    allowed_set = set(allowed_roles)

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        role_name = current_user.role.name if current_user.role else ""
        if role_name not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required role: {', '.join(allowed_roles)}.",
            )
        return current_user

    return _checker


def seed_roles_and_settings(db: Session) -> None:
    from app.models.entities import RetailerSettings

    defaults = {
        ROLE_OWNER: "Full administrative, data approval, forecasting, backup, and financial access.",
        ROLE_MANAGER: "Dashboard, product, calendar, forecast, and employee planning access.",
        ROLE_FINANCE: "Profitability, revenue, and financial report access only.",
    }
    for name, desc in defaults.items():
        if not db.query(Role).filter(Role.name == name).first():
            db.add(Role(name=name, description=desc))
    if not db.query(RetailerSettings).filter(RetailerSettings.id == 1).first():
        db.add(RetailerSettings(id=1, business_name="RetailPulse Store"))
    db.commit()


def log_audit(
    db: Session,
    user: Optional[User],
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    details: Optional[dict] = None,
) -> None:
    entry = AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else "system",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id != "" else "",
        details=details or {},
    )
    db.add(entry)
    db.commit()
