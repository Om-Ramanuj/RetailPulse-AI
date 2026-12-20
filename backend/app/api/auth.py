from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import (
    ROLE_OWNER,
    get_current_user,
    log_audit,
    require_roles,
    seed_roles_and_settings,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.models.entities import Role, User
from app.schemas.auth import (
    BootstrapOwnerRequest,
    LoginRequest,
    SetupStatusResponse,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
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

    user = User(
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
    log_audit(db, user, "owner_bootstrap", "user", str(user.id))
    token = create_access_token(str(user.id), ROLE_OWNER)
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
    token = create_access_token(str(user.id), role_name)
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
    _owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.id.asc()).all()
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
    user = User(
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
        {"email": user.email, "role": payload.role},
    )
    return _to_user_response(user)


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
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
