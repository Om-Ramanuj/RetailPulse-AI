from __future__ import annotations

import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ROLE_OWNER, get_current_user, log_audit, require_roles
from app.models.entities import ForecastResult, ModelVersion, User
from app.services.analytics import _resolve_tenant_currency
from app.services.forecasting import train_and_generate_forecasts
from app.services.reliability import run_reliability_checks

router = APIRouter(prefix="/forecasts", tags=["Forecasting Engine"])


@router.post("/train")
def train_models(
    max_skus: int = Query(default=20, ge=5, le=100),
    branch_id: Optional[int] = Query(default=None),
    owner: User = Depends(require_roles([ROLE_OWNER])),
    db: Session = Depends(get_db),
):
    try:
        summary = train_and_generate_forecasts(
            db,
            max_skus=max_skus,
            tenant_id=owner.tenant_id,
            branch_id=branch_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Forecast training failed: {exc}")

    log_audit(db, owner, "train_forecast_models", "model_version", "batch", summary, tenant_id=owner.tenant_id)
    return summary


@router.get("/models")
def list_models(
    horizon: Optional[str] = Query(default=None),
    active_only: bool = Query(default=True),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ModelVersion).filter(ModelVersion.tenant_id == user.tenant_id)
    if active_only:
        q = q.filter(ModelVersion.is_active == True)  # noqa: E712
    if horizon:
        q = q.filter(ModelVersion.horizon == horizon)
    models = q.order_by(ModelVersion.trained_at.desc(), ModelVersion.is_selected.desc()).all()
    return [
        {
            "id": m.id,
            "model_name": m.model_name,
            "version_tag": m.version_tag,
            "scope_type": m.scope_type,
            "scope_key": m.scope_key,
            "horizon": m.horizon,
            "training_rows": m.training_rows,
            "train_date_start": m.train_date_start,
            "train_date_end": m.train_date_end,
            "eval_period": m.eval_period,
            "is_selected": m.is_selected,
            "is_fallback": m.is_fallback,
            "notes": m.notes,
            "trained_at": m.trained_at.isoformat(),
            "metrics": {mt.metric_name: mt.metric_value for mt in m.metrics},
        }
        for m in models
    ]


@router.get("/results")
def get_forecast_results(
    horizon: str = Query(default="daily", pattern="^(hourly|daily|weekly|monthly|yearly)$"),
    sku_id: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(ForecastResult).filter(
        ForecastResult.tenant_id == user.tenant_id,
        ForecastResult.horizon == horizon,
    )
    if sku_id:
        q = q.filter(ForecastResult.scope_type == "sku", ForecastResult.sku_id == sku_id)
    elif category and category != "ALL":
        q = q.filter(ForecastResult.scope_type == "category", ForecastResult.category == category)
    else:
        q = q.filter(ForecastResult.scope_type == "aggregate")

    rows = q.order_by(ForecastResult.target_date.asc(), ForecastResult.target_hour.asc()).all()
    # Also fetch available SKUs & categories in forecasts for filter dropdowns
    sku_opts = [
        r[0]
        for r in db.query(ForecastResult.sku_id)
        .filter(
            ForecastResult.tenant_id == user.tenant_id,
            ForecastResult.scope_type == "sku",
            ForecastResult.sku_id.isnot(None),
        )
        .distinct()
        .order_by(ForecastResult.sku_id.asc())
        .all()
    ]
    cat_opts = [
        r[0]
        for r in db.query(ForecastResult.category)
        .filter(
            ForecastResult.tenant_id == user.tenant_id,
            ForecastResult.scope_type == "category",
            ForecastResult.category.isnot(None),
        )
        .distinct()
        .order_by(ForecastResult.category.asc())
        .all()
    ]

    cur_info = _resolve_tenant_currency(db, user.tenant_id)
    return {
        "horizon": horizon,
        "currency": cur_info["currency"],
        "currency_confirmed": cur_info["currency_confirmed"],
        "currency_warning": cur_info["currency_warning"],
        "available": len(rows) > 0,
        "available_skus": sku_opts,
        "available_categories": cat_opts,
        "items": [
            {
                "id": r.id,
                "target_date": str(r.target_date),
                "target_hour": r.target_hour,
                "scope_type": r.scope_type,
                "sku_id": r.sku_id,
                "category": r.category,
                "predicted_qty": r.predicted_qty,
                "lower_bound": r.lower_bound,
                "upper_bound": r.upper_bound,
                "predicted_revenue": r.predicted_revenue,
                "reliability_status": r.reliability_status,
                "warnings": r.warnings or [],
                "factors": r.factors or [],
                "model_name": r.model_name,
                "wape_ref": r.wape_ref,
            }
            for r in rows
        ],
    }


@router.get("/reliability")
def get_reliability_report(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return run_reliability_checks(db, tenant_id=user.tenant_id)


@router.get("/export")
def export_forecasts_csv(
    horizon: str = Query(default="daily", pattern="^(hourly|daily|weekly|monthly|yearly)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ForecastResult)
        .filter(ForecastResult.tenant_id == user.tenant_id, ForecastResult.horizon == horizon)
        .order_by(ForecastResult.scope_type.asc(), ForecastResult.target_date.asc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "horizon", "target_date", "target_hour", "scope_type", "sku_id", "category",
        "predicted_qty", "lower_bound", "upper_bound", "predicted_revenue",
        "reliability_status", "model_name", "wape_ref",
    ])
    for r in rows:
        writer.writerow([
            r.horizon, r.target_date, r.target_hour if r.target_hour is not None else "",
            r.scope_type, r.sku_id or "", r.category or "",
            r.predicted_qty, r.lower_bound, r.upper_bound,
            r.predicted_revenue if r.predicted_revenue is not None else "",
            r.reliability_status, r.model_name,
            r.wape_ref if r.wape_ref is not None else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=retailpulse_forecasts_{horizon}.csv"},
    )
