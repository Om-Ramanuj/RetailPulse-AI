from __future__ import annotations

import calendar as pycal
from datetime import date
from typing import Any, Dict, List

import pandas as pd
from sqlalchemy.orm import Session

from app.models.entities import CalendarEvent, ForecastResult, Promotion
from app.services.analytics import load_sales_df


def _workload_band(index_val: float, is_closed: bool = False) -> str:
    if is_closed:
        return "closed"
    if index_val >= 1.15:
        return "high"      # red
    if index_val >= 0.85:
        return "moderate"  # amber
    return "low"           # green


def compute_calendar_patterns(db: Session, tenant_id: int = 1) -> Dict[str, Any]:
    """Learn weekday, weekend, and week-of-month demand indices purely from actual data."""
    df = load_sales_df(db, include_returns=False, tenant_id=tenant_id)
    if df.empty:
        return {
            "has_data": False,
            "weekday_index": [],
            "week_of_month_index": [],
            "weekend_vs_weekday": None,
            "note": "Upload and approve sales data to learn actual calendar patterns.",
        }

    daily = (
        df.groupby("transaction_date", as_index=False)
        .agg(units=("quantity", "sum"), revenue=("net_revenue", "sum"))
    )
    dt = pd.to_datetime(daily["transaction_date"])
    daily["dow"] = dt.dt.dayofweek
    daily["dow_name"] = dt.dt.day_name()
    daily["is_weekend"] = daily["dow"] >= 5
    daily["wom"] = ((dt.dt.day - 1) // 7) + 1
    daily["wom_label"] = daily["wom"].apply(
        lambda w: "First Week" if w == 1 else ("Last Week" if w >= 4 else f"Week {w} (Middle)")
    )

    overall_avg = float(daily["units"].mean()) or 1.0

    # Weekday index (0=Mon .. 6=Sun)
    dow_agg = daily.groupby(["dow", "dow_name"], as_index=False).agg(
        avg_units=("units", "mean"),
        avg_revenue=("revenue", "mean"),
        days_observed=("units", "count"),
    ).sort_values("dow")

    weekday_index = [
        {
            "dow": int(r.dow),
            "day": r.dow_name,
            "avg_units": round(float(r.avg_units), 1),
            "avg_revenue": round(float(r.avg_revenue), 2),
            "demand_index": round(float(r.avg_units) / overall_avg, 2),
            "workload": _workload_band(float(r.avg_units) / overall_avg),
            "days_observed": int(r.days_observed),
        }
        for r in dow_agg.itertuples(index=False)
    ]

    # Week-of-month index
    wom_agg = daily.groupby("wom", as_index=False).agg(
        avg_units=("units", "mean"),
        days_observed=("units", "count"),
    ).sort_values("wom")
    week_of_month = [
        {
            "week": int(r.wom),
            "label": "First Week (1–7)" if r.wom == 1 else (
                "Week 2 (8–14)" if r.wom == 2 else (
                    "Week 3 (15–21)" if r.wom == 3 else "Last Week (22+)"
                )
            ),
            "avg_units": round(float(r.avg_units), 1),
            "demand_index": round(float(r.avg_units) / overall_avg, 2),
            "workload": _workload_band(float(r.avg_units) / overall_avg),
            "days_observed": int(r.days_observed),
        }
        for r in wom_agg.itertuples(index=False)
    ]

    wknd = daily.loc[daily["is_weekend"], "units"]
    wkdy = daily.loc[~daily["is_weekend"], "units"]
    weekend_summary = {
        "weekend_avg_units": round(float(wknd.mean()), 1) if len(wknd) else None,
        "weekday_avg_units": round(float(wkdy.mean()), 1) if len(wkdy) else None,
        "weekend_days_observed": int(len(wknd)),
        "weekday_days_observed": int(len(wkdy)),
        "note": (
            "No weekend trading days appear in the dataset (store may be closed weekends)."
            if len(wknd) == 0
            else "Calculated strictly from observed trading days (never assumed)."
        ),
    }

    return {
        "has_data": True,
        "overall_daily_avg_units": round(overall_avg, 1),
        "weekday_index": weekday_index,
        "week_of_month_index": week_of_month,
        "weekend_vs_weekday": weekend_summary,
        "note": "Demand indices compare each period against the retailer's own overall daily average (1.00 = average).",
    }


def compute_calendar_month(db: Session, year: int, month: int, tenant_id: int = 1) -> Dict[str, Any]:
    df = load_sales_df(db, include_returns=False, tenant_id=tenant_id)
    patterns = compute_calendar_patterns(db, tenant_id=tenant_id)
    dow_lookup = {item["dow"]: item for item in patterns.get("weekday_index", [])}
    overall_avg = float(patterns.get("overall_daily_avg_units", 0.0) or 0.0)

    # Actual historical sales in this month (if any)
    first_d = date(year, month, 1)
    last_day = pycal.monthrange(year, month)[1]
    last_d = date(year, month, last_day)

    actual_by_date: Dict[date, Dict[str, float]] = {}
    if not df.empty:
        sub = df.loc[(df["transaction_date"] >= first_d) & (df["transaction_date"] <= last_d)]
        if not sub.empty:
            grp = sub.groupby("transaction_date").agg(units=("quantity", "sum"), revenue=("net_revenue", "sum"))
            for dt_k, row in grp.iterrows():
                actual_by_date[dt_k] = {"units": float(row["units"]), "revenue": float(row["revenue"])}

    # Stored forecasts in this month
    forecasts = (
        db.query(ForecastResult)
        .filter(
            ForecastResult.tenant_id == tenant_id,
            ForecastResult.horizon == "daily",
            ForecastResult.scope_type == "aggregate",
            ForecastResult.target_date >= first_d,
            ForecastResult.target_date <= last_d,
        )
        .all()
    )
    forecast_by_date = {f.target_date: f for f in forecasts}

    # Custom events & promotions
    events = (
        db.query(CalendarEvent)
        .filter(CalendarEvent.tenant_id == tenant_id, CalendarEvent.event_date <= last_d)
        .all()
    )
    events_by_date: Dict[date, List[Dict[str, Any]]] = {}
    for ev in events:
        end_ev = ev.end_date or ev.event_date
        cur = max(ev.event_date, first_d)
        stop = min(end_ev, last_d)
        while cur <= stop:
            events_by_date.setdefault(cur, []).append({
                "id": ev.id,
                "title": ev.title,
                "event_type": ev.event_type,
                "expected_impact": ev.expected_impact,
                "is_store_closed": ev.is_store_closed,
                "notes": ev.notes,
            })
            cur = date.fromordinal(cur.toordinal() + 1)

    promos = (
        db.query(Promotion)
        .filter(
            Promotion.tenant_id == tenant_id,
            Promotion.start_date <= last_d,
            Promotion.end_date >= first_d,
        )
        .all()
    )
    for p in promos:
        cur = max(p.start_date, first_d)
        stop = min(p.end_date, last_d)
        while cur <= stop:
            events_by_date.setdefault(cur, []).append({
                "id": -p.id,
                "title": f"Promo: {p.name}",
                "event_type": "promotion",
                "expected_impact": "high",
                "is_store_closed": False,
                "notes": f"{p.discount_pct or 0}% discount",
            })
            cur = date.fromordinal(cur.toordinal() + 1)

    days_out: List[Dict[str, Any]] = []
    for day_num in range(1, last_day + 1):
        d = date(year, month, day_num)
        dow = d.weekday()
        day_evs = events_by_date.get(d, [])
        is_closed = any(e["is_store_closed"] for e in day_evs)

        reasons: List[str] = []
        source = "none"
        expected_units = None
        demand_index = None
        workload = "unknown"

        if is_closed:
            workload = "closed"
            reasons.append("Store closure event scheduled.")
            source = "event"
        elif d in actual_by_date:
            expected_units = round(actual_by_date[d]["units"], 1)
            demand_index = round(expected_units / overall_avg, 2) if overall_avg > 0 else 1.0
            workload = _workload_band(demand_index)
            source = "actual"
            reasons.append(f"Observed historical sales ({demand_index:.2f}× daily average).")
        elif d in forecast_by_date:
            f = forecast_by_date[d]
            expected_units = round(float(f.predicted_qty), 1)
            demand_index = round(expected_units / overall_avg, 2) if overall_avg > 0 else 1.0
            workload = _workload_band(demand_index)
            source = "forecast"
            reasons.append(f"Model forecast via {f.model_name} ({demand_index:.2f}× historical daily average).")
        elif dow in dow_lookup:
            info = dow_lookup[dow]
            demand_index = info["demand_index"]
            expected_units = info["avg_units"]
            workload = info["workload"]
            source = "weekday_pattern"
            reasons.append(f"Learned {info['day']} average ({demand_index:.2f}× daily average across {info['days_observed']} observed days).")
        else:
            reasons.append("No historical observations or forecast available for this day.")

        for ev in day_evs:
            if not ev["is_store_closed"]:
                reasons.append(f"{ev['event_type'].title()}: {ev['title']}")

        days_out.append({
            "date": str(d),
            "day": day_num,
            "dow": dow,
            "source": source,
            "expected_units": expected_units,
            "demand_index": demand_index,
            "workload": workload,
            "events": day_evs,
            "reasons": reasons,
        })

    return {
        "year": year,
        "month": month,
        "month_name": pycal.month_name[month],
        "first_weekday": first_d.weekday(),
        "overall_daily_avg_units": overall_avg,
        "days": days_out,
    }
