from __future__ import annotations

import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.currency import normalize_currency_code, resolve_effective_currency
from app.core.database import get_db
from app.core.deps import ROLE_OWNER, get_current_user, log_audit, require_roles
from app.models.entities import AuditLog, Branch, RetailerSettings, Tenant, User

router = APIRouter(prefix="/settings", tags=["Settings"])


class StoreSettingsResponse(BaseModel):
    tenant_id: int
    business_name: str
    country: str
    region: str
    city: str
    currency: str
    currency_confirmed: bool
    currency_warning: Optional[str] = None
    timezone_name: str
    retail_category: str
    has_stock_data: bool
    has_footfall_data: bool
    updated_at: Optional[datetime] = None


class StoreSettingsUpdate(BaseModel):
    business_name: str = Field(min_length=1, max_length=160)
    country: str = Field(default="", max_length=80)
    region: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=120)
    currency: str = Field(default="UNKNOWN", min_length=3, max_length=10)
    currency_confirmed: bool = True
    timezone_name: str = Field(default="UTC", min_length=1, max_length=64)
    retail_category: str = Field(default="general", max_length=64)
    has_stock_data: bool = False
    has_footfall_data: bool = False


class BranchCreateRequest(BaseModel):
    branch_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    country: str = Field(default="", max_length=80)
    state_region: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=120)
    timezone_name: str = Field(default="", max_length=64)


class BranchResponse(BaseModel):
    id: int
    tenant_id: int
    branch_code: str
    name: str
    country: str
    state_region: str
    city: str
    timezone_name: str
    is_active: bool


class AuditLogItem(BaseModel):
    id: int
    user_email: str
    action: str
    resource_type: str
    resource_id: str
    details: dict
    created_at: datetime


def _get_or_create_tenant_settings(db: Session, tenant_id: int) -> RetailerSettings:
    row = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant_id).first()
    if not row:
        tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
        row = RetailerSettings(
            tenant_id=tenant_id,
            business_name=tenant.name if tenant else "My Retail Store",
            country=tenant.country if tenant else "",
            region=tenant.state_region if tenant else "",
            city=tenant.city if tenant else "",
            currency=tenant.currency if tenant else "UNKNOWN",
            currency_confirmed=tenant.currency_confirmed if tenant else False,
            timezone_name=tenant.timezone_name if tenant else "UTC",
            retail_category=tenant.retail_category if tenant else "general",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _to_settings_response(row: RetailerSettings) -> StoreSettingsResponse:
    cur_info = resolve_effective_currency(row.currency, row.currency_confirmed)
    return StoreSettingsResponse(
        tenant_id=row.tenant_id,
        business_name=row.business_name,
        country=row.country,
        region=row.region,
        city=row.city or "",
        currency=cur_info["currency"],
        currency_confirmed=cur_info["currency_confirmed"],
        currency_warning=cur_info["currency_warning"],
        timezone_name=row.timezone_name,
        retail_category=row.retail_category or "general",
        has_stock_data=row.has_stock_data,
        has_footfall_data=row.has_footfall_data,
        updated_at=row.updated_at,
    )


@router.get("/store", response_model=StoreSettingsResponse)
def get_store_settings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _get_or_create_tenant_settings(db, user.tenant_id)
    return _to_settings_response(row)


@router.put("/store", response_model=StoreSettingsResponse)
def update_store_settings(
    payload: StoreSettingsUpdate,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    row = _get_or_create_tenant_settings(db, owner.tenant_id)
    cur = normalize_currency_code(payload.currency)
    confirmed = bool(payload.currency_confirmed) and (cur != "UNKNOWN")

    row.business_name = payload.business_name.strip()
    row.country = payload.country.strip()
    row.region = payload.region.strip()
    row.city = payload.city.strip()
    row.currency = cur
    row.currency_confirmed = confirmed
    row.timezone_name = payload.timezone_name.strip() or "UTC"
    row.retail_category = payload.retail_category.strip() or "general"
    row.has_stock_data = payload.has_stock_data
    row.has_footfall_data = payload.has_footfall_data

    tenant = db.query(Tenant).filter(Tenant.id == owner.tenant_id).first()
    if tenant:
        tenant.name = row.business_name
        tenant.country = row.country
        tenant.state_region = row.region
        tenant.city = row.city
        tenant.currency = row.currency
        tenant.currency_confirmed = row.currency_confirmed
        tenant.timezone_name = row.timezone_name
        tenant.retail_category = row.retail_category
        tenant.has_stock_data = row.has_stock_data
        tenant.has_footfall_data = row.has_footfall_data

    db.commit()
    db.refresh(row)
    log_audit(db, owner, "update_store_settings", "retailer_settings", str(row.id), tenant_id=owner.tenant_id)
    return _to_settings_response(row)


@router.get("/branches", response_model=List[BranchResponse])
def list_branches(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Branch)
        .filter(Branch.tenant_id == user.tenant_id)
        .order_by(Branch.id.asc())
        .all()
    )
    return [
        BranchResponse(
            id=b.id,
            tenant_id=b.tenant_id,
            branch_code=b.branch_code,
            name=b.name,
            country=b.country,
            state_region=b.state_region,
            city=b.city,
            timezone_name=b.timezone_name,
            is_active=b.is_active,
        )
        for b in rows
    ]


@router.post("/branches", response_model=BranchResponse, status_code=201)
def create_branch(
    payload: BranchCreateRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    code = payload.branch_code.strip().upper()
    existing = (
        db.query(Branch)
        .filter(Branch.tenant_id == owner.tenant_id, Branch.branch_code == code)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail=f"Branch code '{code}' already exists.")
    b = Branch(
        tenant_id=owner.tenant_id,
        branch_code=code,
        name=payload.name.strip(),
        country=payload.country.strip(),
        state_region=payload.state_region.strip(),
        city=payload.city.strip(),
        timezone_name=payload.timezone_name.strip(),
    )
    db.add(b)
    db.commit()
    db.refresh(b)
    log_audit(db, owner, "create_branch", "branch", str(b.id), {"code": code}, tenant_id=owner.tenant_id)
    return BranchResponse(
        id=b.id,
        tenant_id=b.tenant_id,
        branch_code=b.branch_code,
        name=b.name,
        country=b.country,
        state_region=b.state_region,
        city=b.city,
        timezone_name=b.timezone_name,
        is_active=b.is_active,
    )


@router.get("/audit-logs", response_model=List[AuditLogItem])
def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.tenant_id == owner.tenant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        AuditLogItem(
            id=r.id,
            user_email=r.user_email,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            details=r.details or {},
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/backup")
def create_backup(
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_dir = settings.backup_path

    if settings.DATABASE_URL.startswith("sqlite:///"):
        db_file = Path(settings.DATABASE_URL.replace("sqlite:///", "", 1))
        if not db_file.exists():
            raise HTTPException(status_code=404, detail="SQLite database file not found.")
        dest = backup_dir / f"retailpulse_backup_{ts}.db"
        src_conn = sqlite3.connect(str(db_file))
        dst_conn = sqlite3.connect(str(dest))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        log_audit(db, owner, "database_backup", "backup", dest.name)
        return {
            "filename": dest.name,
            "size_bytes": dest.stat().st_size,
            "created_at": ts,
            "engine": "sqlite",
        }

    # PostgreSQL backup via pg_dump when available
    if not shutil.which("pg_dump"):
        raise HTTPException(
            status_code=501,
            detail="pg_dump is not installed on this host. Use your managed PostgreSQL provider's automated backup feature.",
        )
    dest = backup_dir / f"retailpulse_backup_{ts}.sql"
    pg_url = settings.DATABASE_URL.replace("postgresql+psycopg2://", "postgresql://")
    result = subprocess.run(
        ["pg_dump", pg_url, "-f", str(dest)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise HTTPException(status_code=500, detail=f"pg_dump failed: {result.stderr[:300]}")
    log_audit(db, owner, "database_backup", "backup", dest.name)
    return {
        "filename": dest.name,
        "size_bytes": dest.stat().st_size,
        "created_at": ts,
        "engine": "postgresql",
    }


@router.get("/backups")
def list_backups(_owner: User = Depends(require_roles([ROLE_OWNER]))):
    backup_dir = get_settings().backup_path
    files = []
    for p in sorted(backup_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.name.startswith("retailpulse_backup_"):
            files.append(
                {
                    "filename": p.name,
                    "size_bytes": p.stat().st_size,
                    "modified_at": datetime.fromtimestamp(
                        p.stat().st_mtime, tz=timezone.utc
                    ).isoformat(),
                }
            )
    return files
