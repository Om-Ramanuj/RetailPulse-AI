from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class BootstrapOwnerRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    business_name: str = Field(default="My Retail Store", min_length=1, max_length=160)
    country: str = Field(default="", max_length=80)
    state_region: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=120)
    currency: str = Field(default="UNKNOWN", max_length=10)
    timezone_name: str = Field(default="UTC", max_length=64)


class RegisterBusinessRequest(BaseModel):
    business_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    country: str = Field(default="", max_length=80)
    state_region: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=120)
    currency: str = Field(default="UNKNOWN", max_length=10)
    timezone_name: str = Field(default="UTC", max_length=64)
    retail_category: str = Field(default="general", max_length=64)


class TenantInviteCreateRequest(BaseModel):
    email: EmailStr
    role: str = Field(pattern="^(OWNER|MANAGER|FINANCE)$")
    branch_id: Optional[int] = None
    expires_hours: int = Field(default=72, ge=1, le=720)


class AcceptInviteRequest(BaseModel):
    invite_token: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)


class UserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(pattern="^(OWNER|MANAGER|FINANCE)$")
    default_branch_id: Optional[int] = None


class UserUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    role: Optional[str] = Field(default=None, pattern="^(OWNER|MANAGER|FINANCE)$")
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    default_branch_id: Optional[int] = None


class UserResponse(BaseModel):
    id: int
    tenant_id: int
    tenant_name: str = ""
    default_branch_id: Optional[int] = None
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class SetupStatusResponse(BaseModel):
    needs_setup: bool
    app_name: str
