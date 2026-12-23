from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.core.currency import resolve_effective_currency
from app.models.entities import (
    DatasetVersion,
    ForecastResult,
    Promotion,
    RetailerSettings,
    SalesTransaction,
)

INITIAL_SCORE_WEIGHTS = {
    "demand_momentum": 0.25,
    "seasonal_strength": 0.20,
    "demand_consistency": 0.15,
    "promotion_response": 0.15,
    "sales_growth": 0.15,
    "forecast_reliability": 0.10,
}


def load_sales_df(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    category: Optional[str] = None,
    include_returns: bool = True,
    demo_mode: Optional[bool] = None,
    tenant_id: int = 1,
    branch_id: Optional[int] = None,
) -> pd.DataFrame:
    q = db.query(
        SalesTransaction.transaction_id,
        SalesTransaction.transaction_datetime,
        SalesTransaction.transaction_date,
        SalesTransaction.has_time_component,
        SalesTransaction.sku_id,
        SalesTransaction.product_name,
        SalesTransaction.category,
        SalesTransaction.quantity,
        SalesTransaction.unit_price,
        SalesTransaction.discount_amount,
        SalesTransaction.net_revenue,
        SalesTransaction.is_return,
        SalesTransaction.is_demo,
    ).filter(SalesTransaction.tenant_id == tenant_id)
    if branch_id is not None:
        q = q.filter(SalesTransaction.branch_id == branch_id)
    if start_date:
        q = q.filter(SalesTransaction.transaction_date >= start_date)
    if end_date:
        q = q.filter(SalesTransaction.transaction_date <= end_date)
    if category and category != "ALL":
        q = q.filter(SalesTransaction.category == category)
    if not include_returns:
        q = q.filter(SalesTransaction.is_return == False)  # noqa: E712
    if demo_mode is not None:
        q = q.filter(SalesTransaction.is_demo == demo_mode)

    rows = q.all()
    if not rows:
        return pd.DataFrame(
            columns=[
                "transaction_id", "transaction_datetime", "transaction_date",
                "has_time_component", "sku_id", "product_name", "category",
                "quantity", "unit_price", "discount_amount", "net_revenue",
                "is_return", "is_demo",
            ]
        )
    df = pd.DataFrame(
        rows,
        columns=[
            "transaction_id", "transaction_datetime", "transaction_date",
            "has_time_component", "sku_id", "product_name", "category",
            "quantity", "unit_price", "discount_amount", "net_revenue",
            "is_return", "is_demo",
        ],
    )
    df["transaction_date"] = pd.to_datetime(df["transaction_date"]).dt.date
    return df


def _clip_score(val: float) -> float:
    return round(float(max(0.0, min(100.0, val))), 1)


def _resolve_tenant_currency(db: Session, tenant_id: int) -> Dict[str, Any]:
    settings_row = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant_id).first()
    latest_ds = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.tenant_id == tenant_id, DatasetVersion.is_active == True)  # noqa: E712
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )
    return resolve_effective_currency(
        tenant_currency=settings_row.currency if settings_row else "UNKNOWN",
        tenant_confirmed=bool(settings_row.currency_confirmed) if settings_row else False,
        dataset_currency=latest_ds.currency_code if latest_ds else None,
        dataset_confirmed=bool(latest_ds.currency_confirmed) if latest_ds else False,
    )


def compute_overview(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    category: Optional[str] = None,
    tenant_id: int = 1,
    branch_id: Optional[int] = None,
) -> Dict[str, Any]:
    df = load_sales_df(
        db,
        start_date=start_date,
        end_date=end_date,
        category=category,
        tenant_id=tenant_id,
        branch_id=branch_id,
    )
    settings_row = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant_id).first()
    cur_info = _resolve_tenant_currency(db, tenant_id)
    currency = cur_info["currency"]

    if df.empty:
        return {
            "has_data": False,
            "currency": currency,
            "currency_confirmed": cur_info["currency_confirmed"],
            "currency_warning": cur_info["currency_warning"],
            "kpis": {
                "total_revenue": 0.0,
                "total_units": 0.0,
                "total_transactions": 0,
                "active_skus": 0,
                "active_categories": 0,
                "avg_order_value": None,
                "return_units": 0.0,
            },
            "date_range": None,
            "has_timestamps": False,
            "is_demo_included": False,
            "daily_trend": [],
            "top_products": [],
            "category_share": [],
            "warnings": ["No approved sales data loaded yet. Go to Data Management to upload and approve a file."],
        }

    sales_only = df.loc[~df["is_return"]].copy()
    returns_df = df.loc[df["is_return"]].copy()

    total_rev = float(df["net_revenue"].sum())
    total_units = float(sales_only["quantity"].sum())
    return_units = float(abs(returns_df["quantity"].sum()))

    has_order_ids = bool(sales_only["transaction_id"].notna().any())
    if has_order_ids:
        tx_count = int(sales_only["transaction_id"].dropna().nunique())
        aov: Optional[float] = round(total_rev / tx_count, 2) if tx_count > 0 else None
    else:
        tx_count = int(len(sales_only))
        aov = None  # Never fabricate Average Order Value without order/invoice IDs

    # Daily trend (only observed dates — never invent zeros for missing dates)
    daily = (
        sales_only.groupby("transaction_date", as_index=False)
        .agg(
            revenue=("net_revenue", "sum"),
            units=("quantity", "sum"),
            transactions=("sku_id", "count"),
        )
        .sort_values("transaction_date")
    )
    daily_trend = [
        {
            "date": str(r.transaction_date),
            "revenue": round(float(r.revenue), 2),
            "units": round(float(r.units), 2),
            "transactions": int(r.transactions),
        }
        for r in daily.itertuples(index=False)
    ]

    # Top 10 products by revenue & by quantity
    prod_agg = sales_only.groupby(["sku_id", "product_name", "category"], as_index=False).agg(
        revenue=("net_revenue", "sum"),
        units=("quantity", "sum"),
        active_days=("transaction_date", "nunique"),
    )
    top_prod = prod_agg.sort_values("revenue", ascending=False).head(10)
    top_products = [
        {
            "sku_id": r.sku_id,
            "product_name": r.product_name,
            "category": r.category,
            "revenue": round(float(r.revenue), 2),
            "units": round(float(r.units), 2),
        }
        for r in top_prod.itertuples(index=False)
    ]

    top_qty_df = prod_agg.sort_values("units", ascending=False).head(10)
    top_products_by_qty = [
        {
            "sku_id": r.sku_id,
            "product_name": r.product_name,
            "category": r.category,
            "units": round(float(r.units), 2),
            "revenue": round(float(r.revenue), 2),
        }
        for r in top_qty_df.itertuples(index=False)
    ]

    # Slow-moving products (only when >= 14 observed days exist in the dataset)
    min_d = df["transaction_date"].min()
    max_d = df["transaction_date"].max()
    observed_days = int(sales_only["transaction_date"].nunique())
    slow_moving_products: List[Dict[str, Any]] = []
    if observed_days >= 14 and len(prod_agg) >= 5:
        slow_df = prod_agg.sort_values(["units", "revenue"], ascending=[True, True]).head(5)
        slow_moving_products = [
            {
                "sku_id": r.sku_id,
                "product_name": r.product_name,
                "category": r.category,
                "units": round(float(r.units), 2),
                "revenue": round(float(r.revenue), 2),
                "active_days": int(r.active_days),
            }
            for r in slow_df.itertuples(index=False)
        ]

    # Increasing vs decreasing products (compare second half vs first half of dataset span, >= 10 active days)
    rising_products: List[Dict[str, Any]] = []
    declining_products: List[Dict[str, Any]] = []
    if (max_d - min_d).days >= 14:
        mid_d = min_d + timedelta(days=(max_d - min_d).days // 2)
        h1 = sales_only.loc[sales_only["transaction_date"] <= mid_d].groupby("sku_id")["quantity"].sum()
        h2 = sales_only.loc[sales_only["transaction_date"] > mid_d].groupby("sku_id")["quantity"].sum()
        trend_rows = []
        for r in prod_agg.itertuples(index=False):
            if r.active_days < 6:
                continue
            q1 = float(h1.get(r.sku_id, 0.0))
            q2 = float(h2.get(r.sku_id, 0.0))
            if q1 >= 5:
                chg_pct = round((q2 - q1) / q1 * 100.0, 1)
                trend_rows.append({
                    "sku_id": r.sku_id,
                    "product_name": r.product_name,
                    "category": r.category,
                    "change_pct": chg_pct,
                    "units": round(float(r.units), 2),
                })
        rising_products = sorted([x for x in trend_rows if x["change_pct"] > 10], key=lambda x: x["change_pct"], reverse=True)[:5]
        declining_products = sorted([x for x in trend_rows if x["change_pct"] < -10], key=lambda x: x["change_pct"])[:5]

    # Weekly & Monthly trends
    dt_series = pd.to_datetime(sales_only["transaction_date"])
    sales_only["week_start"] = dt_series.dt.to_period("W").apply(lambda p: str(p.start_time.date()))
    sales_only["month_key"] = dt_series.dt.to_period("M").astype(str)
    weekly_trend = [
        {"period": r.week_start, "revenue": round(float(r.revenue), 2), "units": round(float(r.units), 2)}
        for r in sales_only.groupby("week_start", as_index=False)
        .agg(revenue=("net_revenue", "sum"), units=("quantity", "sum"))
        .sort_values("week_start")
        .itertuples(index=False)
    ]
    monthly_trend = [
        {"period": r.month_key, "revenue": round(float(r.revenue), 2), "units": round(float(r.units), 2)}
        for r in sales_only.groupby("month_key", as_index=False)
        .agg(revenue=("net_revenue", "sum"), units=("quantity", "sum"))
        .sort_values("month_key")
        .itertuples(index=False)
    ]

    # Peak shopping days & hours (hours ONLY if genuine timestamps exist)
    day_df = sales_only.copy()
    day_df["day_name"] = pd.to_datetime(day_df["transaction_date"]).dt.day_name()
    peak_days_agg = (
        day_df.groupby("day_name", as_index=False)
        .agg(units=("quantity", "sum"), revenue=("net_revenue", "sum"))
        .sort_values("units", ascending=False)
    )
    peak_shopping_days = [
        {"day": r.day_name, "units": round(float(r.units), 1), "revenue": round(float(r.revenue), 2)}
        for r in peak_days_agg.itertuples(index=False)
    ]

    peak_shopping_hours: List[Dict[str, Any]] = []
    if bool(df["has_time_component"].any()):
        ts_only = sales_only.loc[sales_only["has_time_component"]].copy()
        ts_only["hour"] = pd.to_datetime(ts_only["transaction_datetime"], utc=True).dt.hour
        hr_agg = (
            ts_only.groupby("hour", as_index=False)
            .agg(units=("quantity", "sum"), revenue=("net_revenue", "sum"))
            .sort_values("units", ascending=False)
        )
        peak_shopping_hours = [
            {"hour": int(r.hour), "label": f"{int(r.hour):02d}:00", "units": round(float(r.units), 1)}
            for r in hr_agg.head(6).itertuples(index=False)
        ]

    # Category share
    cat_agg = (
        sales_only.groupby("category", as_index=False)
        .agg(revenue=("net_revenue", "sum"), units=("quantity", "sum"))
        .sort_values("revenue", ascending=False)
    )
    total_cat_rev = float(cat_agg["revenue"].sum()) or 1.0
    category_share = [
        {
            "category": r.category,
            "revenue": round(float(r.revenue), 2),
            "units": round(float(r.units), 2),
            "share_pct": round(float(r.revenue) / total_cat_rev * 100.0, 1),
        }
        for r in cat_agg.itertuples(index=False)
    ]

    calendar_span = (max_d - min_d).days + 1
    missing_days = max(0, calendar_span - observed_days)

    # Simple, plain-language insights grounded strictly in observed data
    retailer_insights: List[str] = []
    if top_products_by_qty:
        best_q = top_products_by_qty[0]
        retailer_insights.append(
            f"Best-selling product by units: {best_q['product_name']} ({best_q['units']:,.0f} units sold)."
        )
    if top_products:
        best_r = top_products[0]
        retailer_insights.append(
            f"Highest revenue product: {best_r['product_name']} ({best_r['category']})."
        )
    if peak_shopping_days:
        retailer_insights.append(
            f"Busiest shopping day: {peak_shopping_days[0]['day']} ({peak_shopping_days[0]['units']:,.0f} units)."
        )
    if peak_shopping_hours:
        retailer_insights.append(
            f"Peak shopping hour: {peak_shopping_hours[0]['label']} ({peak_shopping_hours[0]['units']:,.0f} units)."
        )
    elif not bool(df["has_time_component"].any()):
        retailer_insights.append("Peak shopping hours cannot be shown because your file has dates without time-of-day.")

    warnings: List[str] = []
    if bool(df["is_demo"].any()):
        warnings.append(
            f"Includes historical DEMONSTRATION dataset ({min_d} to {max_d}). Not live current-year sales."
        )
    if missing_days > 0:
        warnings.append(
            f"{missing_days} calendar day(s) within {min_d}–{max_d} have no recorded transactions. Treated as missing/unknown, not automatically zero sales."
        )
    if not bool(df["has_time_component"].any()):
        warnings.append("No transaction timestamps present; hourly analytics and hourly forecasts are disabled.")
    if cur_info["currency_warning"]:
        warnings.append(cur_info["currency_warning"])
    if not (settings_row and settings_row.has_stock_data):
        warnings.append("Stock availability data is absent. Observed sales may underestimate true demand during stockouts.")

    return {
        "has_data": True,
        "currency": currency,
        "currency_confirmed": cur_info["currency_confirmed"],
        "currency_warning": cur_info["currency_warning"],
        "kpis": {
            "total_revenue": round(total_rev, 2),
            "total_units": round(total_units, 2),
            "total_transactions": tx_count,
            "active_skus": int(sales_only["sku_id"].nunique()),
            "active_categories": int(sales_only["category"].nunique()),
            "avg_order_value": aov,
            "return_units": round(return_units, 2),
        },
        "date_range": {
            "start": str(min_d),
            "end": str(max_d),
            "observed_days": observed_days,
            "calendar_span_days": calendar_span,
            "missing_days": missing_days,
        },
        "has_timestamps": bool(df["has_time_component"].any()),
        "is_demo_included": bool(df["is_demo"].any()),
        "daily_trend": daily_trend,
        "weekly_trend": weekly_trend,
        "monthly_trend": monthly_trend,
        "top_products": top_products,
        "top_products_by_qty": top_products_by_qty,
        "slow_moving_products": slow_moving_products,
        "rising_products": rising_products,
        "declining_products": declining_products,
        "peak_shopping_days": peak_shopping_days,
        "peak_shopping_hours": peak_shopping_hours,
        "retailer_insights": retailer_insights,
        "category_share": category_share,
        "warnings": warnings,
    }


def _score_single_sku(
    sku_df: pd.DataFrame,
    global_max_date: date,
    promo_dates: set[date],
    forecast_reliability_map: Dict[str, tuple[float, str]],
    has_any_promos: bool,
) -> Dict[str, Any]:
    sku_id = str(sku_df["sku_id"].iloc[0])
    product_name = str(sku_df["product_name"].iloc[0])
    category = str(sku_df["category"].iloc[0])

    sales = sku_df.loc[~sku_df["is_return"]].copy()
    total_units = float(sales["quantity"].sum())
    total_rev = float(sales["net_revenue"].sum())
    active_days = int(sales["transaction_date"].nunique())
    obs_count = int(len(sales))

    if active_days == 0 or obs_count == 0:
        return {
            "sku_id": sku_id,
            "product_name": product_name,
            "category": category,
            "total_units": 0.0,
            "total_revenue": 0.0,
            "avg_unit_price": 0.0,
            "active_days": 0,
            "growth_pct": None,
            "consistency_cv": None,
            "intelligence_score": None,
            "score_status": "Insufficient History",
            "components": {},
            "missing_components": list(INITIAL_SCORE_WEIGHTS.keys()),
            "forecast_reliability": "insufficient_history",
            "predicted_next_30d": None,
        }

    daily = sales.groupby("transaction_date")["quantity"].sum().sort_index()
    avg_price = float(sales["net_revenue"].sum() / total_units) if total_units > 0 else 0.0

    # Future demand from latest stored forecasts (if any)
    f_info = forecast_reliability_map.get(sku_id)
    f_rel_status = f_info[1] if f_info else "not_forecasted"

    # Require at least 10 active days and 10 rows to compute a defensible score
    if active_days < 10 or obs_count < 10:
        return {
            "sku_id": sku_id,
            "product_name": product_name,
            "category": category,
            "total_units": round(total_units, 2),
            "total_revenue": round(total_rev, 2),
            "avg_unit_price": round(avg_price, 2),
            "active_days": active_days,
            "growth_pct": None,
            "consistency_cv": None,
            "intelligence_score": None,
            "score_status": "Insufficient History",
            "components": {},
            "missing_components": ["At least 10 active sales days required for scoring"],
            "forecast_reliability": "insufficient_history",
            "predicted_next_30d": None,
        }

    # Build available component scores (0-100)
    components: Dict[str, float] = {}
    missing_components: List[str] = []

    # 1. Demand Momentum (last 30d vs prior 30d relative to SKU's max date window)
    cutoff_30 = global_max_date - timedelta(days=30)
    cutoff_60 = global_max_date - timedelta(days=60)
    recent_30 = float(sales.loc[sales["transaction_date"] > cutoff_30, "quantity"].sum())
    prev_30 = float(
        sales.loc[(sales["transaction_date"] > cutoff_60) & (sales["transaction_date"] <= cutoff_30), "quantity"].sum()
    )
    if prev_30 > 0:
        mom_ratio = (recent_30 - prev_30) / prev_30
        components["demand_momentum"] = _clip_score(50.0 + mom_ratio * 40.0)
    else:
        # Compare last half vs first half of available window
        mid = len(daily) // 2
        first_h = float(daily.iloc[:mid].mean())
        second_h = float(daily.iloc[mid:].mean())
        if first_h > 0:
            mom_ratio = (second_h - first_h) / first_h
            components["demand_momentum"] = _clip_score(50.0 + mom_ratio * 40.0)
        else:
            missing_components.append("demand_momentum")

    # 2. Calendar & Seasonal Strength (weekday spread / peak concentration)
    sales["dow"] = pd.to_datetime(sales["transaction_date"]).dt.dayofweek
    dow_mean = sales.groupby("dow")["quantity"].sum()
    if len(dow_mean) >= 3 and dow_mean.mean() > 0:
        peak_ratio = float(dow_mean.max() / dow_mean.mean())
        # Moderate repeatable pattern is rewarded cleanly
        components["seasonal_strength"] = _clip_score(45.0 + min(peak_ratio - 1.0, 2.0) * 25.0)
    else:
        missing_components.append("seasonal_strength")

    # 3. Demand Consistency (inverse CV on active daily quantities)
    mean_d = float(daily.mean())
    std_d = float(daily.std(ddof=0)) if len(daily) > 1 else 0.0
    cv = (std_d / mean_d) if mean_d > 0 else 9.9
    components["demand_consistency"] = _clip_score(100.0 / (1.0 + 0.65 * cv))

    # 4. Promotion Response (only when promotions exist!)
    if has_any_promos and promo_dates:
        on_promo = sales.loc[sales["transaction_date"].isin(promo_dates), "quantity"]
        off_promo = sales.loc[~sales["transaction_date"].isin(promo_dates), "quantity"]
        if len(on_promo) >= 2 and len(off_promo) >= 5 and off_promo.mean() > 0:
            lift = (float(on_promo.mean()) - float(off_promo.mean())) / float(off_promo.mean())
            components["promotion_response"] = _clip_score(50.0 + lift * 45.0)
        else:
            missing_components.append("promotion_response")
    else:
        missing_components.append("promotion_response (no promotion records)")

    # 5. Sales Growth (linear half-over-half growth percentage)
    mid_idx = max(1, len(daily) // 2)
    early_sum = float(daily.iloc[:mid_idx].sum())
    late_sum = float(daily.iloc[mid_idx:].sum())
    if early_sum > 0:
        growth_pct = ((late_sum - early_sum) / early_sum) * 100.0
        components["sales_growth"] = _clip_score(50.0 + growth_pct * 0.5)
    else:
        growth_pct = None
        missing_components.append("sales_growth")

    # 6. Forecast Reliability & Data Quality
    if f_info:
        components["forecast_reliability"] = _clip_score(f_info[0])
    else:
        # Based on data coverage density only, honestly labeled
        span = max(1, (daily.index.max() - daily.index.min()).days + 1)
        density = active_days / span
        components["forecast_reliability"] = _clip_score(40.0 + density * 50.0)
        missing_components.append("forecast_reliability (using data density; run forecasting for model score)")

    # Re-normalize weights across available components only
    weight_map = {
        "demand_momentum": INITIAL_SCORE_WEIGHTS["demand_momentum"],
        "seasonal_strength": INITIAL_SCORE_WEIGHTS["seasonal_strength"],
        "demand_consistency": INITIAL_SCORE_WEIGHTS["demand_consistency"],
        "promotion_response": INITIAL_SCORE_WEIGHTS["promotion_response"],
        "sales_growth": INITIAL_SCORE_WEIGHTS["sales_growth"],
        "forecast_reliability": INITIAL_SCORE_WEIGHTS["forecast_reliability"],
    }
    used_weight = sum(weight_map[k] for k in components)
    if used_weight > 0:
        final_score = sum(components[k] * (weight_map[k] / used_weight) for k in components)
        final_score = round(float(final_score), 1)
    else:
        final_score = None

    if final_score is None:
        status_label = "Insufficient History"
    elif final_score >= 75:
        status_label = "Strong"
    elif final_score >= 55:
        status_label = "Steady"
    else:
        status_label = "Watch"

    return {
        "sku_id": sku_id,
        "product_name": product_name,
        "category": category,
        "total_units": round(total_units, 2),
        "total_revenue": round(total_rev, 2),
        "avg_unit_price": round(avg_price, 2),
        "active_days": active_days,
        "growth_pct": round(growth_pct, 1) if growth_pct is not None else None,
        "consistency_cv": round(cv, 2),
        "intelligence_score": final_score,
        "score_status": status_label,
        "components": components,
        "missing_components": missing_components,
        "forecast_reliability": f_rel_status,
        "predicted_next_30d": None,
    }


def compute_product_intelligence(
    db: Session,
    category: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: str = "total_revenue",
    page: int = 1,
    page_size: int = 25,
    tenant_id: int = 1,
    branch_id: Optional[int] = None,
) -> Dict[str, Any]:
    df = load_sales_df(db, category=category, tenant_id=tenant_id, branch_id=branch_id)
    cur_info = _resolve_tenant_currency(db, tenant_id)
    if df.empty:
        return {
            "currency": cur_info["currency"],
            "currency_confirmed": cur_info["currency_confirmed"],
            "currency_warning": cur_info["currency_warning"],
            "items": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "weights": INITIAL_SCORE_WEIGHTS,
            "note": "No approved sales data available yet.",
        }

    # Optional promotion dates
    promos = db.query(Promotion).filter(Promotion.tenant_id == tenant_id).all()
    promo_dates: set[date] = set()
    for p in promos:
        cur = p.start_date
        while cur <= p.end_date:
            promo_dates.add(cur)
            cur += timedelta(days=1)

    # Forecast reliability per SKU (from latest stored forecasts)
    f_rows = (
        db.query(ForecastResult.sku_id, ForecastResult.reliability_status, ForecastResult.wape_ref)
        .filter(ForecastResult.tenant_id == tenant_id, ForecastResult.sku_id.isnot(None))
        .all()
    )
    rel_map: Dict[str, tuple[float, str]] = {}
    rel_score_lookup = {"high": 90.0, "moderate": 70.0, "low": 45.0, "insufficient_history": 25.0}
    for sku_id, rel_status, wape_ref in f_rows:
        if sku_id:
            sc = rel_score_lookup.get(rel_status, 50.0)
            if wape_ref is not None:
                sc = max(10.0, min(98.0, 100.0 - float(wape_ref) * 100.0))
            rel_map[sku_id] = (sc, rel_status)

    # Predicted next 30d demand from daily forecasts
    today_f = (
        db.query(ForecastResult.sku_id, ForecastResult.predicted_qty)
        .filter(
            ForecastResult.tenant_id == tenant_id,
            ForecastResult.horizon == "daily",
            ForecastResult.sku_id.isnot(None),
        )
        .all()
    )
    pred_sums: Dict[str, float] = {}
    for sku_id, pqty in today_f:
        if sku_id:
            pred_sums[sku_id] = pred_sums.get(sku_id, 0.0) + float(pqty)

    global_max = df["transaction_date"].max()
    if search:
        s_low = search.strip().lower()
        mask = (
            df["sku_id"].astype(str).str.lower().str.contains(s_low, na=False)
            | df["product_name"].astype(str).str.lower().str.contains(s_low, na=False)
            | df["category"].astype(str).str.lower().str.contains(s_low, na=False)
        )
        df = df.loc[mask]

    results: List[Dict[str, Any]] = []
    for _sku, grp in df.groupby("sku_id", sort=False):
        item = _score_single_sku(grp, global_max, promo_dates, rel_map, bool(promos))
        if item["sku_id"] in pred_sums:
            item["predicted_next_30d"] = round(pred_sums[item["sku_id"]], 1)
        results.append(item)

    # Sort safely
    def _sort_key(x: Dict[str, Any]):
        val = x.get(sort_by)
        return (val is not None, val if val is not None else -1e18)

    results.sort(key=_sort_key, reverse=True)
    # Assign revenue rank
    by_rev = sorted(results, key=lambda x: x["total_revenue"], reverse=True)
    rank_lookup = {r["sku_id"]: idx + 1 for idx, r in enumerate(by_rev)}
    for r in results:
        r["rank"] = rank_lookup.get(r["sku_id"], 0)

    total = len(results)
    start = (page - 1) * page_size
    end = start + page_size

    return {
        "currency": cur_info["currency"],
        "currency_confirmed": cur_info["currency_confirmed"],
        "currency_warning": cur_info["currency_warning"],
        "items": results[start:end],
        "total": total,
        "page": page,
        "page_size": page_size,
        "weights": INITIAL_SCORE_WEIGHTS,
        "note": (
            "Product Intelligence Score uses initial design weights (not universal constants) "
            "and re-normalizes across available components. Demand intelligence is distinct from profitability."
        ),
    }


def compute_product_detail(
    db: Session,
    sku_id: str,
    tenant_id: int = 1,
    branch_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    df = load_sales_df(db, tenant_id=tenant_id, branch_id=branch_id)
    sku_df = df.loc[df["sku_id"] == sku_id].copy()
    if sku_df.empty:
        return None
    promos = db.query(Promotion).filter(Promotion.tenant_id == tenant_id).all()
    promo_dates: set[date] = set()
    for p in promos:
        cur = p.start_date
        while cur <= p.end_date:
            promo_dates.add(cur)
            cur += timedelta(days=1)

    global_max = df["transaction_date"].max()
    summary = _score_single_sku(sku_df, global_max, promo_dates, {}, bool(promos))

    sales = sku_df.loc[~sku_df["is_return"]]
    daily = (
        sales.groupby("transaction_date", as_index=False)
        .agg(units=("quantity", "sum"), revenue=("net_revenue", "sum"))
        .sort_values("transaction_date")
    )
    history = [
        {"date": str(r.transaction_date), "units": round(float(r.units), 2), "revenue": round(float(r.revenue), 2)}
        for r in daily.itertuples(index=False)
    ]

    forecasts = (
        db.query(ForecastResult)
        .filter(ForecastResult.tenant_id == tenant_id, ForecastResult.sku_id == sku_id)
        .order_by(ForecastResult.target_date.asc())
        .limit(90)
        .all()
    )
    f_series = [
        {
            "date": str(f.target_date),
            "horizon": f.horizon,
            "predicted_qty": round(float(f.predicted_qty), 2),
            "lower_bound": round(float(f.lower_bound), 2),
            "upper_bound": round(float(f.upper_bound), 2),
            "reliability_status": f.reliability_status,
        }
        for f in forecasts
    ]

    cur_info = _resolve_tenant_currency(db, tenant_id)
    return {
        "currency": cur_info["currency"],
        "currency_warning": cur_info["currency_warning"],
        "summary": summary,
        "history": history,
        "forecasts": f_series,
        "weights": INITIAL_SCORE_WEIGHTS,
    }


def compute_category_comparison(
    db: Session,
    tenant_id: int = 1,
    branch_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    df = load_sales_df(db, include_returns=False, tenant_id=tenant_id, branch_id=branch_id)
    if df.empty:
        return []
    agg = (
        df.groupby("category", as_index=False)
        .agg(
            revenue=("net_revenue", "sum"),
            units=("quantity", "sum"),
            skus=("sku_id", "nunique"),
            active_days=("transaction_date", "nunique"),
            transactions=("sku_id", "count"),
        )
        .sort_values("revenue", ascending=False)
    )
    total_rev = float(agg["revenue"].sum()) or 1.0
    return [
        {
            "category": r.category,
            "revenue": round(float(r.revenue), 2),
            "units": round(float(r.units), 2),
            "skus": int(r.skus),
            "active_days": int(r.active_days),
            "transactions": int(r.transactions),
            "share_pct": round(float(r.revenue) / total_rev * 100.0, 1),
        }
        for r in agg.itertuples(index=False)
    ]
