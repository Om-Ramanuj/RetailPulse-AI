from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.models.entities import RetailerSettings
from app.services.analytics import load_sales_df


def run_reliability_checks(db: Session, tenant_id: int = 1) -> Dict[str, Any]:
    """Audit approved sales data for reliability risks before/alongside forecasting."""
    df = load_sales_df(db, include_returns=True, tenant_id=tenant_id)
    settings_row = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant_id).first()
    has_stock = bool(settings_row and settings_row.has_stock_data)

    if df.empty:
        return {
            "overall_status": "no_data",
            "checks": [],
            "missing_dates_count": 0,
            "missing_dates_sample": [],
            "outliers": [],
            "duplicate_collisions": 0,
            "drift_alerts": [],
            "insufficient_history_skus": 0,
            "has_timestamps": False,
            "history_months": 0.0,
        }

    sales = df.loc[~df["is_return"]].copy()
    has_timestamps = bool(df["has_time_component"].any())

    min_d = sales["transaction_date"].min()
    max_d = sales["transaction_date"].max()
    all_dates = {min_d + timedelta(days=i) for i in range((max_d - min_d).days + 1)}
    observed_dates = set(sales["transaction_date"].unique())
    missing_dates = sorted(all_dates - observed_dates)
    history_months = round(((max_d - min_d).days + 1) / 30.44, 1)

    checks: List[Dict[str, Any]] = []

    # A. Missing Data
    if missing_dates:
        checks.append({
            "id": "missing_data",
            "title": "Missing Calendar Periods",
            "status": "warning",
            "summary": (
                f"{len(missing_dates)} calendar day(s) between {min_d} and {max_d} have no sales rows. "
                "Missing records are NOT automatically treated as confirmed zero sales."
            ),
        })
    else:
        checks.append({
            "id": "missing_data",
            "title": "Missing Calendar Periods",
            "status": "ok",
            "summary": f"Every calendar day from {min_d} to {max_d} has recorded activity.",
        })

    # B. Duplicate invoice-line collisions (flag only, never auto-merge)
    dup_collisions = 0
    if sales["transaction_id"].notna().any():
        dup_collisions = int(
            sales.duplicated(subset=["transaction_id", "sku_id", "transaction_date"], keep=False).sum()
        )
    if dup_collisions > 0:
        checks.append({
            "id": "duplicates",
            "title": "Possible Duplicate Invoice Lines",
            "status": "warning",
            "summary": (
                f"{dup_collisions} row(s) share identical invoice ID, SKU, and date. "
                "Verify in Data Management so distinct lines are not confused with duplicates."
            ),
        })
    else:
        checks.append({
            "id": "duplicates",
            "title": "Duplicate Records",
            "status": "ok",
            "summary": "No duplicate invoice-line collisions detected in active sales data.",
        })

    # C. Stockouts
    if not has_stock:
        checks.append({
            "id": "stockouts",
            "title": "Stock Availability Unknown",
            "status": "warning",
            "summary": (
                "No inventory stock-availability dataset is connected. "
                "Observed sales may underestimate true customer demand during stockout periods."
            ),
        })
    else:
        checks.append({
            "id": "stockouts",
            "title": "Stock Availability",
            "status": "ok",
            "summary": "Stock-availability flag enabled in store settings.",
        })

    # D. Outliers (IQR method on daily total units — flagged for review, never auto-deleted)
    daily = sales.groupby("transaction_date")["quantity"].sum().sort_index()
    outliers: List[Dict[str, Any]] = []
    if len(daily) >= 14:
        q1 = float(daily.quantile(0.25))
        q3 = float(daily.quantile(0.75))
        iqr = q3 - q1
        lower_fence = max(0.0, q1 - 1.8 * iqr)
        upper_fence = q3 + 1.8 * iqr
        for dt_val, qty_val in daily.items():
            if qty_val > upper_fence:
                outliers.append({
                    "date": str(dt_val),
                    "units": round(float(qty_val), 2),
                    "type": "spike",
                    "reason": f"Above IQR upper threshold ({upper_fence:.1f} units). May be a genuine festival/promo peak — review before excluding.",
                })
            elif qty_val < lower_fence and iqr > 0:
                outliers.append({
                    "date": str(dt_val),
                    "units": round(float(qty_val), 2),
                    "type": "drop",
                    "reason": f"Below IQR lower threshold ({lower_fence:.1f} units). Could be closure, incomplete upload, or low-demand day.",
                })
        checks.append({
            "id": "outliers",
            "title": "Unusual Sales Spikes & Drops",
            "status": "warning" if outliers else "ok",
            "summary": (
                f"Flagged {len(outliers)} outlier day(s) for Owner review (none automatically deleted)."
                if outliers
                else "No extreme daily spikes or drops detected."
            ),
        })

    # E. Insufficient history SKUs
    sku_days = sales.groupby("sku_id")["transaction_date"].nunique()
    insufficient_skus = int((sku_days < 14).sum())
    total_skus = int(len(sku_days))
    if insufficient_skus > 0:
        checks.append({
            "id": "insufficient_history",
            "title": "Insufficient SKU History",
            "status": "warning",
            "summary": (
                f"{insufficient_skus} of {total_skus} SKU(s) have fewer than 14 active sales days. "
                "These fall back to simple/category averages with low reliability flags."
            ),
        })

    # F. Demand drift (recent 30d vs preceding 60d mean)
    drift_alerts: List[Dict[str, Any]] = []
    if len(daily) >= 45:
        recent_cutoff = max_d - timedelta(days=30)
        prior_cutoff = max_d - timedelta(days=90)
        recent_vals = daily.loc[daily.index > recent_cutoff]
        prior_vals = daily.loc[(daily.index > prior_cutoff) & (daily.index <= recent_cutoff)]
        if len(recent_vals) >= 7 and len(prior_vals) >= 14 and prior_vals.mean() > 0:
            pct_shift = ((float(recent_vals.mean()) - float(prior_vals.mean())) / float(prior_vals.mean())) * 100.0
            if abs(pct_shift) >= 25.0:
                drift_alerts.append({
                    "scope": "Store Aggregate",
                    "shift_pct": round(pct_shift, 1),
                    "direction": "increase" if pct_shift > 0 else "decline",
                    "message": (
                        f"Recent 30-day average ({recent_vals.mean():.1f} units/day) shifted {pct_shift:+.1f}% "
                        f"vs prior period ({prior_vals.mean():.1f} units/day). Review and consider retraining."
                    ),
                })

        # Category-level drift
        cat_daily = sales.groupby(["category", "transaction_date"])["quantity"].sum().reset_index()
        for cat_name, grp in cat_daily.groupby("category"):
            g = grp.set_index("transaction_date")["quantity"]
            r_v = g.loc[g.index > recent_cutoff]
            p_v = g.loc[(g.index > prior_cutoff) & (g.index <= recent_cutoff)]
            if len(r_v) >= 5 and len(p_v) >= 10 and p_v.mean() > 0:
                ps = ((float(r_v.mean()) - float(p_v.mean())) / float(p_v.mean())) * 100.0
                if abs(ps) >= 35.0:
                    drift_alerts.append({
                        "scope": f"Category: {cat_name}",
                        "shift_pct": round(ps, 1),
                        "direction": "increase" if ps > 0 else "decline",
                        "message": f"Category '{cat_name}' shifted {ps:+.1f}% recently.",
                    })

    checks.append({
        "id": "drift",
        "title": "Demand Pattern Drift",
        "status": "warning" if drift_alerts else "ok",
        "summary": (
            f"Detected {len(drift_alerts)} demand shift alert(s). Evaluate model metrics before retraining."
            if drift_alerts
            else "No major recent demand drift detected."
        ),
    })

    # G. Long-term history caveat
    if history_months < 24:
        checks.append({
            "id": "annual_horizon",
            "title": "Annual Pattern Depth",
            "status": "warning",
            "summary": (
                f"Dataset spans ~{history_months} months. Two or more full years are needed to reliably "
                "separate annual seasonality from short-term trends; yearly forecasts carry wider uncertainty."
            ),
        })

    has_warnings = any(c["status"] == "warning" for c in checks)
    return {
        "overall_status": "warning" if has_warnings else "healthy",
        "checks": checks,
        "missing_dates_count": len(missing_dates),
        "missing_dates_sample": [str(d) for d in missing_dates[:20]],
        "outliers": sorted(outliers, key=lambda x: x["date"], reverse=True)[:25],
        "duplicate_collisions": dup_collisions,
        "drift_alerts": drift_alerts,
        "insufficient_history_skus": insufficient_skus,
        "has_timestamps": has_timestamps,
        "history_months": history_months,
    }
