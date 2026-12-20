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
from app.core.database import get_db
from app.core.deps import ROLE_OWNER, get_current_user, log_audit, require_roles
from app.models.entities import AuditLog, RetailerSettings, User

router = APIRouter(prefix="/settings", tags=["Settings"])


class StoreSettingsResponse(BaseModel):
    business_name: str
    country: str
    region: str
    currency: str
    timezone_name: str
    has_stock_data: bool
    has_footfall_data: bool
    updated_at: Optional[datetime] = None


class StoreSettingsUpdate(BaseModel):
    business_name: str = Field(min_length=1, max_length=160)
    country: str = Field(min_length=1, max_length=80)
    region: str = Field(default="", max_length=120)
    currency: str = Field(min_length=3, max_length=10)
    timezone_name: str = Field(min_length=1, max_length=64)
    has_stock_data: bool = False
    has_footfall_data: bool = False


class AuditLogItem(BaseModel):
    id: int
    user_email: str
    action: str
    resource_type: str
    resource_id: str
    details: dict
    created_at: datetime


@router.get("/store", response_model=StoreSettingsResponse)
def get_store_settings(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(RetailerSettings).filter(RetailerSettings.id == 1).first()
    if not row:
        row = RetailerSettings(id=1, business_name="RetailPulse Store")
        db.add(row)
        db.commit()
        db.refresh(row)
    return StoreSettingsResponse(
        business_name=row.business_name,
        country=row.country,
        region=row.region,
        currency=row.currency,
        timezone_name=row.timezone_name,
        has_stock_data=row.has_stock_data,
        has_footfall_data=row.has_footfall_data,
        updated_at=row.updated_at,
    )


@router.put("/store", response_model=StoreSettingsResponse)
def update_store_settings(
    payload: StoreSettingsUpdate,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    row = db.query(RetailerSettings).filter(RetailerSettings.id == 1).first()
    if not row:
        row = RetailerSettings(id=1)
        db.add(row)
    row.business_name = payload.business_name.strip()
    row.country = payload.country.strip()
    row.region = payload.region.strip()
    row.currency = payload.currency.strip().upper()
    row.timezone_name = payload.timezone_name.strip()
    row.has_stock_data = payload.has_stock_data
    row.has_footfall_data = payload.has_footfall_data
    db.commit()
    db.refresh(row)
    log_audit(db, owner, "update_store_settings", "retailer_settings", "1")
    return StoreSettingsResponse(
        business_name=row.business_name,
        country=row.country,
        region=row.region,
        currency=row.currency,
        timezone_name=row.timezone_name,
        has_stock_data=row.has_stock_data,
        has_footfall_data=row.has_footfall_data,
        updated_at=row.updated_at,
    )


@router.get("/audit-logs", response_model=List[AuditLogItem])
def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    _owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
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
