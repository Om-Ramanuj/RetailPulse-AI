from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ROLE_MANAGER, ROLE_OWNER, get_current_user, log_audit, require_roles
from app.models.entities import EmployeeShift, User
from app.services.planning import compute_workload_guidance

router = APIRouter(prefix="/planning", tags=["Employee Planning"])


class ShiftCreateRequest(BaseModel):
    employee_name: str = Field(min_length=2, max_length=120)
    role_title: str = Field(default="Sales Associate", max_length=80)
    shift_date: date
    start_hour: int = Field(default=9, ge=0, le=23)
    end_hour: int = Field(default=17, ge=1, le=24)
    status: str = Field(pattern="^(available|scheduled|holiday|unavailable)$", default="available")
    notes: str = ""


@router.get("/workload")
def get_workload(
    user: User = Depends(require_roles([ROLE_OWNER, ROLE_MANAGER])),
    db: Session = Depends(get_db),
):
    return compute_workload_guidance(db, tenant_id=user.tenant_id)


@router.get("/shifts")
def list_shifts(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    user: User = Depends(require_roles([ROLE_OWNER, ROLE_MANAGER])),
    db: Session = Depends(get_db),
):
    q = db.query(EmployeeShift).filter(EmployeeShift.tenant_id == user.tenant_id)
    if start_date:
        q = q.filter(EmployeeShift.shift_date >= start_date)
    if end_date:
        q = q.filter(EmployeeShift.shift_date <= end_date)
    rows = q.order_by(EmployeeShift.shift_date.asc(), EmployeeShift.start_hour.asc()).all()
    return [
        {
            "id": r.id,
            "employee_name": r.employee_name,
            "role_title": r.role_title,
            "shift_date": str(r.shift_date),
            "start_hour": r.start_hour,
            "end_hour": r.end_hour,
            "status": r.status,
            "notes": r.notes,
        }
        for r in rows
    ]


@router.post("/shifts", status_code=status.HTTP_201_CREATED)
def create_shift(
    payload: ShiftCreateRequest,
    user: User = Depends(require_roles([ROLE_OWNER, ROLE_MANAGER])),
    db: Session = Depends(get_db),
):
    if payload.end_hour <= payload.start_hour:
        raise HTTPException(status_code=400, detail="end_hour must be greater than start_hour.")
    s = EmployeeShift(
        tenant_id=user.tenant_id,
        employee_name=payload.employee_name.strip(),
        role_title=payload.role_title.strip(),
        shift_date=payload.shift_date,
        start_hour=payload.start_hour,
        end_hour=payload.end_hour,
        status=payload.status,
        notes=payload.notes.strip(),
        created_by_id=user.id,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    log_audit(db, user, "create_shift", "employee_shift", str(s.id), {"employee": s.employee_name, "date": str(s.shift_date)})
    return {"id": s.id, "employee_name": s.employee_name, "shift_date": str(s.shift_date)}


@router.delete("/shifts/{shift_id}")
def delete_shift(
    shift_id: int,
    user: User = Depends(require_roles([ROLE_OWNER, ROLE_MANAGER])),
    db: Session = Depends(get_db),
):
    s = (
        db.query(EmployeeShift)
        .filter(EmployeeShift.id == shift_id, EmployeeShift.tenant_id == user.tenant_id)
        .first()
    )
    if not s:
        raise HTTPException(status_code=404, detail="Shift entry not found.")
    db.delete(s)
    db.commit()
    log_audit(db, user, "delete_shift", "employee_shift", str(shift_id))
    return {"message": "Shift removed."}
