from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.entities import User
from app.services.analytics import (
    compute_category_comparison,
    compute_overview,
    compute_product_detail,
    compute_product_intelligence,
)

router = APIRouter(prefix="/analytics", tags=["Analytics & Product Intelligence"])


@router.get("/overview")
def get_overview(
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    category: Optional[str] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_overview(db, start_date=start_date, end_date=end_date, category=category)


@router.get("/products")
def get_products(
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="total_revenue", pattern="^(total_revenue|total_units|intelligence_score|active_days|growth_pct)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=5, le=200),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_product_intelligence(
        db,
        category=category,
        search=search,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get("/products/{sku_id}")
def get_product_detail(
    sku_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    detail = compute_product_detail(db, sku_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"SKU '{sku_id}' not found.")
    return detail


@router.get("/categories")
def get_categories(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return compute_category_comparison(db)
