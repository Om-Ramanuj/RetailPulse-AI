from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.currency import normalize_currency_code
from app.core.database import get_db
from app.core.deps import (
    ROLE_OWNER,
    get_current_user,
    log_audit,
    require_roles,
    resolve_authorized_branch_id,
    seed_roles_and_settings,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.models.entities import Branch, RetailerSettings, Role, Tenant, TenantInvite, User
from app.schemas.auth import (
    AcceptInviteRequest,
    BootstrapOwnerRequest,
    LoginRequest,
    RegisterBusinessRequest,
    SetupStatusResponse,
    TenantInviteCreateRequest,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _slugify_tenant(name: str, db: Session) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "retailer"
    slug = base[:80]
    idx = 1
    while db.query(Tenant).filter(Tenant.slug == slug).first():
        idx += 1
        slug = f"{base[:72]}-{idx}"
    return slug


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        tenant_id=user.tenant_id,
        tenant_name=user.tenant.name if user.tenant else "",
        default_branch_id=user.default_branch_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.name if user.role else "",
        is_active=user.is_active,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


@router.get("/setup-status", response_model=SetupStatusResponse)
def setup_status(db: Session = Depends(get_db)):
    user_count = db.query(User).count()
    return SetupStatusResponse(
        needs_setup=(user_count == 0),
        app_name=get_settings().APP_NAME,
    )


@router.post("/bootstrap", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def bootstrap_owner(payload: BootstrapOwnerRequest, db: Session = Depends(get_db)):
    """Create the very first OWNER account when the database has zero users."""
    seed_roles_and_settings(db)
    if db.query(User).count() > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="System is already initialized. Ask the Owner to create accounts.",
        )
    owner_role = db.query(Role).filter(Role.name == ROLE_OWNER).first()
    if not owner_role:
        raise HTTPException(status_code=500, detail="OWNER role missing.")

    cur = normalize_currency_code(payload.currency)
    tenant = db.query(Tenant).filter(Tenant.id == 1).first()
    if tenant:
        tenant.name = payload.business_name.strip()
        tenant.country = payload.country.strip()
        tenant.state_region = payload.state_region.strip()
        tenant.city = payload.city.strip()
        tenant.currency = cur
        tenant.currency_confirmed = cur != "UNKNOWN"
        tenant.timezone_name = payload.timezone_name.strip() or "UTC"
        rs = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant.id).first()
        if rs:
            rs.business_name = tenant.name
            rs.country = tenant.country
            rs.region = tenant.state_region
            rs.city = tenant.city
            rs.currency = tenant.currency
            rs.currency_confirmed = tenant.currency_confirmed
            rs.timezone_name = tenant.timezone_name
    branch = db.query(Branch).filter(Branch.tenant_id == 1).first()

    user = User(
        tenant_id=1,
        default_branch_id=branch.id if branch else None,
        email=payload.email.lower().strip(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=owner_role.id,
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(db, user, "owner_bootstrap", "user", str(user.id), tenant_id=user.tenant_id)
    token = create_access_token(str(user.id), ROLE_OWNER, tenant_id=user.tenant_id)
    return TokenResponse(access_token=token, user=_to_user_response(user))


@router.post("/register-business", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_business(payload: RegisterBusinessRequest, db: Session = Depends(get_db)):
    """Create a brand-new isolated business tenant with its own OWNER account.

    Registering with an existing business name ALWAYS creates a separate tenant
    and never grants access to another company's data.
    """
    seed_roles_and_settings(db)
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )
    owner_role = db.query(Role).filter(Role.name == ROLE_OWNER).first()
    if not owner_role:
        raise HTTPException(status_code=500, detail="OWNER role missing.")

    cur = normalize_currency_code(payload.currency)
    tenant = Tenant(
        name=payload.business_name.strip(),
        slug=_slugify_tenant(payload.business_name, db),
        country=payload.country.strip(),
        state_region=payload.state_region.strip(),
        city=payload.city.strip(),
        currency=cur,
        currency_confirmed=(cur != "UNKNOWN"),
        timezone_name=payload.timezone_name.strip() or "UTC",
        retail_category=payload.retail_category.strip() or "general",
    )
    db.add(tenant)
    db.flush()

    branch = Branch(
        tenant_id=tenant.id,
        branch_code="MAIN",
        name="Main Branch",
        country=tenant.country,
        state_region=tenant.state_region,
        city=tenant.city,
        timezone_name=tenant.timezone_name,
    )
    db.add(branch)
    db.flush()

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

    user = User(
        tenant_id=tenant.id,
        default_branch_id=branch.id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=owner_role.id,
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(db, user, "register_business", "tenant", str(tenant.id), tenant_id=tenant.id)
    token = create_access_token(str(user.id), ROLE_OWNER, tenant_id=tenant.id)
    return TokenResponse(access_token=token, user=_to_user_response(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    log_audit(db, user, "login", "user", str(user.id))
    role_name = user.role.name if user.role else ""
    token = create_access_token(str(user.id), role_name, tenant_id=user.tenant_id)
    return TokenResponse(access_token=token, user=_to_user_response(user))


@router.post("/logout")
def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    log_audit(db, current_user, "logout", "user", str(current_user.id))
    return {"message": "Logged out. Please discard the client token."}


@router.get("/me", response_model=UserResponse)
def read_me(current_user: User = Depends(get_current_user)):
    return _to_user_response(current_user)


@router.get("/users", response_model=List[UserResponse])
def list_users(
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    users = (
        db.query(User)
        .filter(User.tenant_id == owner.tenant_id)
        .order_by(User.id.asc())
        .all()
    )
    return [_to_user_response(u) for u in users]


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )
    role = db.query(Role).filter(Role.name == payload.role).first()
    if not role:
        raise HTTPException(status_code=400, detail="Invalid role specified.")
    branch_id = resolve_authorized_branch_id(db, owner.tenant_id, payload.default_branch_id)
    user = User(
        tenant_id=owner.tenant_id,
        default_branch_id=branch_id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=role.id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(
        db,
        owner,
        "create_user",
        "user",
        str(user.id),
        {"email": user.email, "role": payload.role, "branch_id": branch_id},
        tenant_id=owner.tenant_id,
    )
    return _to_user_response(user)


@router.post("/invites", status_code=status.HTTP_201_CREATED)
def create_invite(
    payload: TenantInviteCreateRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="A user with this email already exists.")
    branch_id = resolve_authorized_branch_id(db, owner.tenant_id, payload.branch_id)
    token = secrets.token_urlsafe(32)
    invite = TenantInvite(
        tenant_id=owner.tenant_id,
        branch_id=branch_id,
        email=email,
        role_name=payload.role,
        invite_token=token,
        invited_by_id=owner.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=payload.expires_hours),
    )
    db.add(invite)
    db.commit()
    log_audit(
        db,
        owner,
        "create_invite",
        "tenant_invite",
        str(invite.id),
        {"email": email, "role": payload.role},
        tenant_id=owner.tenant_id,
    )
    return {
        "invite_token": token,
        "email": email,
        "role": payload.role,
        "expires_at": invite.expires_at.isoformat(),
    }


@router.post("/accept-invite", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def accept_invite(payload: AcceptInviteRequest, db: Session = Depends(get_db)):
    invite = (
        db.query(TenantInvite)
        .filter(TenantInvite.invite_token == payload.invite_token.strip())
        .first()
    )
    if not invite or invite.accepted_at is not None:
        raise HTTPException(status_code=404, detail="Invalid or already used invitation token.")
    exp = invite.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Invitation token has expired.")
    if db.query(User).filter(User.email == invite.email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    role = db.query(Role).filter(Role.name == invite.role_name).first()
    if not role:
        raise HTTPException(status_code=400, detail="Invalid role on invitation.")

    user = User(
        tenant_id=invite.tenant_id,
        default_branch_id=invite.branch_id,
        email=invite.email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role_id=role.id,
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    invite.accepted_at = datetime.now(timezone.utc)
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(db, user, "accept_invite", "user", str(user.id), tenant_id=user.tenant_id)
    token = create_access_token(str(user.id), role.name, tenant_id=user.tenant_id)
    return TokenResponse(access_token=token, user=_to_user_response(user))


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .filter(User.id == user_id, User.tenant_id == owner.tenant_id)
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None:
        role = db.query(Role).filter(Role.name == payload.role).first()
        if not role:
            raise HTTPException(status_code=400, detail="Invalid role.")
        user.role_id = role.id
    if payload.is_active is not None:
        if user.id == owner.id and not payload.is_active:
            raise HTTPException(
                status_code=400, detail="Owner cannot deactivate their own account."
            )
        user.is_active = payload.is_active
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)

    db.commit()
    db.refresh(user)
    log_audit(db, owner, "update_user", "user", str(user.id))
    return _to_user_response(user)
