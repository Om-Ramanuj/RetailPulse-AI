from __future__ import annotations

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ROLE_OWNER, get_current_user, log_audit, require_roles
from app.models.entities import CalendarEvent, Promotion, RetailerSettings, User
from app.services.calendar_service import compute_calendar_month, compute_calendar_patterns
from app.services.public_calendar import analyze_festival_product_impact, get_public_calendar_for_location

router = APIRouter(prefix="/calendar", tags=["Calendar Intelligence"])


class EventCreateRequest(BaseModel):
    event_date: date
    end_date: Optional[date] = None
    title: str = Field(min_length=2, max_length=160)
    event_type: str = Field(pattern="^(holiday|festival|promotion|closure|custom)$", default="custom")
    expected_impact: str = Field(pattern="^(low|moderate|high|closed|unknown)$", default="unknown")
    is_store_closed: bool = False
    notes: str = ""


class PromotionCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    start_date: date
    end_date: date
    sku_id: Optional[str] = None
    category: Optional[str] = None
    discount_pct: Optional[float] = Field(default=None, ge=0, le=100)
    notes: str = ""


@router.get("/patterns")
def get_patterns(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_calendar_patterns(db, tenant_id=user.tenant_id)


@router.get("/month")
def get_month(
    year: int = Query(ge=2000, le=2040),
    month: int = Query(ge=1, le=12),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_calendar_month(db, year, month, tenant_id=user.tenant_id)


@router.get("/public-events")
def get_public_events(
    year: Optional[int] = Query(default=None, ge=2000, le=2040),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rs = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == user.tenant_id).first()
    years = [year] if year else None
    return get_public_calendar_for_location(
        db,
        country=rs.country if rs else "",
        region=rs.region if rs else "",
        city=rs.city if rs else "",
        timezone_name=rs.timezone_name if rs else "UTC",
        years=years,
    )


@router.get("/festival-impact")
def get_festival_impact(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return analyze_festival_product_impact(db, tenant_id=user.tenant_id)


@router.get("/events")
def list_events(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(CalendarEvent)
        .filter(CalendarEvent.tenant_id == user.tenant_id)
        .order_by(CalendarEvent.event_date.desc())
        .all()
    )
    return [
        {
            "id": e.id,
            "event_date": str(e.event_date),
            "end_date": str(e.end_date) if e.end_date else None,
            "title": e.title,
            "event_type": e.event_type,
            "expected_impact": e.expected_impact,
            "is_store_closed": e.is_store_closed,
            "notes": e.notes,
        }
        for e in rows
    ]


@router.post("/events", status_code=status.HTTP_201_CREATED)
def create_event(
    payload: EventCreateRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    ev = CalendarEvent(
        tenant_id=owner.tenant_id,
        event_date=payload.event_date,
        end_date=payload.end_date,
        title=payload.title.strip(),
        event_type=payload.event_type,
        expected_impact="closed" if payload.is_store_closed else payload.expected_impact,
        is_store_closed=payload.is_store_closed,
        notes=payload.notes.strip(),
        created_by_id=owner.id,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    log_audit(db, owner, "create_calendar_event", "calendar_event", str(ev.id), {"title": ev.title})
    return {
        "id": ev.id,
        "event_date": str(ev.event_date),
        "end_date": str(ev.end_date) if ev.end_date else None,
        "title": ev.title,
        "event_type": ev.event_type,
        "expected_impact": ev.expected_impact,
        "is_store_closed": ev.is_store_closed,
        "notes": ev.notes,
    }


@router.delete("/events/{event_id}")
def delete_event(
    event_id: int,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    ev = (
        db.query(CalendarEvent)
        .filter(CalendarEvent.id == event_id, CalendarEvent.tenant_id == owner.tenant_id)
        .first()
    )
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found.")
    db.delete(ev)
    db.commit()
    log_audit(db, owner, "delete_calendar_event", "calendar_event", str(event_id))
    return {"message": "Event deleted."}


@router.get("/promotions")
def list_promotions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Promotion)
        .filter(Promotion.tenant_id == user.tenant_id)
        .order_by(Promotion.start_date.desc())
        .all()
    )
    return [
        {
            "id": p.id,
            "name": p.name,
            "start_date": str(p.start_date),
            "end_date": str(p.end_date),
            "sku_id": p.sku_id,
            "category": p.category,
            "discount_pct": p.discount_pct,
            "notes": p.notes,
        }
        for p in rows
    ]


@router.post("/promotions", status_code=status.HTTP_201_CREATED)
def create_promotion(
    payload: PromotionCreateRequest,
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="end_date cannot precede start_date.")
    p = Promotion(
        tenant_id=owner.tenant_id,
        name=payload.name.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
        sku_id=payload.sku_id,
        category=payload.category,
        discount_pct=payload.discount_pct,
        notes=payload.notes.strip(),
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    log_audit(db, owner, "create_promotion", "promotion", str(p.id), {"name": p.name})
    return {"id": p.id, "name": p.name}
