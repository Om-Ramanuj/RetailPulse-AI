from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
from sqlalchemy.orm import Session

from app.models.entities import EmployeeShift, ForecastResult, RetailerSettings
from app.services.analytics import load_sales_df

DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def compute_workload_guidance(db: Session, tenant_id: int = 1) -> Dict[str, Any]:
    df = load_sales_df(db, include_returns=False, tenant_id=tenant_id)
    settings_row = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant_id).first()
    has_footfall = bool(settings_row and settings_row.has_footfall_data)

    if df.empty:
        return {
            "has_data": False,
            "has_timestamps": False,
            "metric_label": "Transaction Traffic Proxy" if not has_footfall else "Customer Traffic",
            "weekday_guidance": [],
            "hourly_heatmap": [],
            "upcoming_peaks": [],
            "notes": ["Upload and approve sales data to compute workload guidance."],
        }

    has_ts = bool(df["has_time_component"].any())

    # Count unique invoices/lines per day as traffic proxy (explicitly NOT footfall)
    if df["transaction_id"].notna().any():
        daily_traffic = (
            df.groupby("transaction_date", as_index=False)
            .agg(transactions=("transaction_id", "nunique"), units=("quantity", "sum"))
        )
    else:
        daily_traffic = (
            df.groupby("transaction_date", as_index=False)
            .agg(transactions=("sku_id", "count"), units=("quantity", "sum"))
        )

    dt = pd.to_datetime(daily_traffic["transaction_date"])
    daily_traffic["dow"] = dt.dt.dayofweek
    avg_tx = float(daily_traffic["transactions"].mean()) or 1.0

    dow_agg = daily_traffic.groupby("dow", as_index=False).agg(
        avg_transactions=("transactions", "mean"),
        avg_units=("units", "mean"),
        days=("transactions", "count"),
    )

    weekday_guidance: List[Dict[str, Any]] = []
    for r in dow_agg.sort_values("dow").itertuples(index=False):
        idx = float(r.avg_transactions) / avg_tx
        band = "high" if idx >= 1.15 else ("moderate" if idx >= 0.85 else "low")
        guidance = (
            "Increase shift availability — peak traffic proxy."
            if band == "high"
            else ("Standard coverage — moderate expected activity." if band == "moderate" else "Lighter window — suitable for stock replenishment or training.")
        )
        weekday_guidance.append({
            "dow": int(r.dow),
            "day": DAY_NAMES[int(r.dow)],
            "avg_transactions": round(float(r.avg_transactions), 1),
            "avg_units": round(float(r.avg_units), 1),
            "workload_index": round(idx, 2),
            "band": band,
            "guidance": guidance,
            "days_observed": int(r.days),
        })

    # Hourly heatmap ONLY if genuine timestamps exist
    hourly_heatmap: List[Dict[str, Any]] = []
    if has_ts:
        ts_df = df.loc[df["has_time_component"]].copy()
        ts_df["dt"] = pd.to_datetime(ts_df["transaction_datetime"], utc=True)
        ts_df["dow"] = ts_df["dt"].dt.dayofweek
        ts_df["hour"] = ts_df["dt"].dt.hour
        ts_df["d_only"] = ts_df["dt"].dt.date

        if ts_df["transaction_id"].notna().any():
            cell = (
                ts_df.groupby(["dow", "hour", "d_only"], as_index=False)["transaction_id"]
                .nunique()
                .rename(columns={"transaction_id": "tx"})
            )
        else:
            cell = (
                ts_df.groupby(["dow", "hour", "d_only"], as_index=False)["sku_id"]
                .count()
                .rename(columns={"sku_id": "tx"})
            )
        h_agg = cell.groupby(["dow", "hour"], as_index=False)["tx"].mean()
        max_tx = float(h_agg["tx"].max()) or 1.0
        for r in h_agg.sort_values(["dow", "hour"]).itertuples(index=False):
            ratio = float(r.tx) / max_tx
            band = "high" if ratio >= 0.65 else ("moderate" if ratio >= 0.30 else "low")
            hourly_heatmap.append({
                "dow": int(r.dow),
                "day": DAY_NAMES[int(r.dow)],
                "hour": int(r.hour),
                "avg_transactions": round(float(r.tx), 1),
                "intensity": round(ratio, 2),
                "band": band,
            })

    # Upcoming predicted peak days from stored daily forecasts
    upcoming_f = (
        db.query(ForecastResult)
        .filter(
            ForecastResult.tenant_id == tenant_id,
            ForecastResult.horizon == "daily",
            ForecastResult.scope_type == "aggregate",
        )
        .order_by(ForecastResult.target_date.asc())
        .limit(14)
        .all()
    )
    avg_units = float(daily_traffic["units"].mean()) or 1.0
    upcoming_peaks = []
    for f in upcoming_f:
        idx = float(f.predicted_qty) / avg_units
        band = "high" if idx >= 1.15 else ("moderate" if idx >= 0.85 else "low")
        upcoming_peaks.append({
            "date": str(f.target_date),
            "day": f.target_date.strftime("%A"),
            "predicted_units": round(float(f.predicted_qty), 1),
            "workload_index": round(idx, 2),
            "band": band,
            "reliability_status": f.reliability_status,
        })

    shifts = db.query(EmployeeShift).filter(EmployeeShift.tenant_id == tenant_id).all()
    notes = [
        (
            "Without visitor-counter data, transaction counts are shown as a traffic proxy — NOT actual customer footfall."
            if not has_footfall
            else "Traffic figures reflect connected footfall configuration."
        ),
        (
            "Workload guidance indicates relative busyness only. Exact required headcount is NOT calculated "
            "without staffing productivity and shift-capacity data."
        ),
    ]
    if not has_ts:
        notes.append("Hourly workload heatmap is unavailable because the uploaded dataset lacks transaction timestamps.")
    if not shifts:
        notes.append("No employee shifts entered yet. Add availability or holiday entries to plan coverage alongside demand.")

    return {
        "has_data": True,
        "has_timestamps": has_ts,
        "metric_label": "Transaction Traffic Proxy" if not has_footfall else "Customer Traffic",
        "overall_avg_transactions": round(avg_tx, 1),
        "weekday_guidance": weekday_guidance,
        "hourly_heatmap": hourly_heatmap,
        "upcoming_peaks": upcoming_peaks,
        "notes": notes,
    }
