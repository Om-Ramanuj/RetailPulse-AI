from __future__ import annotations

from typing import Callable, Optional, Sequence

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.entities import AuditLog, Branch, RetailerSettings, Role, Tenant, User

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
    if user.tenant and not user.tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This business account is currently inactive.",
        )
    return user


def get_current_tenant_id(current_user: User = Depends(get_current_user)) -> int:
    return int(current_user.tenant_id)


def resolve_authorized_branch_id(
    db: Session,
    tenant_id: int,
    branch_id: Optional[int],
) -> Optional[int]:
    """Verify branch_id belongs to the authorized tenant; raise 404/403 otherwise."""
    if branch_id is None:
        return None
    branch = (
        db.query(Branch)
        .filter(Branch.id == branch_id, Branch.tenant_id == tenant_id, Branch.is_active == True)  # noqa: E712
        .first()
    )
    if branch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found or not accessible for this business.",
        )
    return branch.id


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
    defaults = {
        ROLE_OWNER: "Full administrative, data approval, forecasting, backup, and financial access.",
        ROLE_MANAGER: "Dashboard, product, calendar, forecast, and employee planning access.",
        ROLE_FINANCE: "Profitability, revenue, and financial report access only.",
    }
    for name, desc in defaults.items():
        if not db.query(Role).filter(Role.name == name).first():
            db.add(Role(name=name, description=desc))
    db.flush()

    tenant = db.query(Tenant).filter(Tenant.id == 1).first()
    if not tenant:
        tenant = Tenant(
            id=1,
            name="Default Retail Store",
            slug="default-retail-store",
            country="",
            state_region="",
            city="",
            currency="UNKNOWN",
            currency_confirmed=False,
            timezone_name="UTC",
            retail_category="general",
        )
        db.add(tenant)
        db.flush()

    if not db.query(Branch).filter(Branch.tenant_id == tenant.id).first():
        db.add(
            Branch(
                tenant_id=tenant.id,
                branch_code="MAIN",
                name="Main Branch",
            )
        )

    if not db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant.id).first():
        db.add(
            RetailerSettings(
                tenant_id=tenant.id,
                business_name=tenant.name,
                country=tenant.country,
                region=tenant.state_region,
                city=tenant.city,
                currency=tenant.currency,
                currency_confirmed=tenant.currency_confirmed,
                timezone_name=tenant.timezone_name,
                retail_category=tenant.retail_category,
            )
        )
    db.commit()


def log_audit(
    db: Session,
    user: Optional[User],
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    details: Optional[dict] = None,
    tenant_id: Optional[int] = None,
) -> None:
    resolved_tenant = tenant_id if tenant_id is not None else (user.tenant_id if user else 1)
    entry = AuditLog(
        tenant_id=resolved_tenant,
        user_id=user.id if user else None,
        user_email=user.email if user else "system",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id != "" else "",
        details=details or {},
    )
    db.add(entry)
    db.commit()
