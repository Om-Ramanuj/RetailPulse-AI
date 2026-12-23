from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd
from sqlalchemy.orm import Session

from app.core.currency import resolve_effective_currency
from app.models.entities import DatasetVersion, PurchaseTransaction, RetailerSettings
from app.services.analytics import load_sales_df


def compute_profitability(db: Session, tenant_id: int = 1) -> Dict[str, Any]:
    """Compute honest COGS, gross profit, and gross margin ONLY when purchase-cost data exists.

    Uses weighted-average purchase cost per SKU (accounting for purchase returns when present).
    Never computes gross profit from selling price alone; never labels gross profit as net profit.
    """
    settings_row = db.query(RetailerSettings).filter(RetailerSettings.tenant_id == tenant_id).first()
    latest_ds = (
        db.query(DatasetVersion)
        .filter(DatasetVersion.tenant_id == tenant_id, DatasetVersion.is_active == True)  # noqa: E712
        .order_by(DatasetVersion.version_number.desc())
        .first()
    )
    cur_info = resolve_effective_currency(
        tenant_currency=settings_row.currency if settings_row else "UNKNOWN",
        tenant_confirmed=bool(settings_row.currency_confirmed) if settings_row else False,
        dataset_currency=latest_ds.currency_code if latest_ds else None,
        dataset_confirmed=bool(latest_ds.currency_confirmed) if latest_ds else False,
    )
    currency = cur_info["currency"]

    purchases = db.query(PurchaseTransaction).filter(PurchaseTransaction.tenant_id == tenant_id).all()
    sales_df = load_sales_df(db, include_returns=True, tenant_id=tenant_id)

    if not purchases:
        top_rev: List[Dict[str, Any]] = []
        if not sales_df.empty:
            s_only = sales_df.loc[~sales_df["is_return"]]
            tr = (
                s_only.groupby(["sku_id", "product_name", "category"], as_index=False)["net_revenue"]
                .sum()
                .sort_values("net_revenue", ascending=False)
                .head(10)
            )
            top_rev = [
                {
                    "sku_id": r.sku_id,
                    "product_name": r.product_name,
                    "category": r.category,
                    "revenue": round(float(r.net_revenue), 2),
                }
                for r in tr.itertuples(index=False)
            ]
        return {
            "profitability_available": False,
            "currency": currency,
            "reason": (
                "Purchase-cost data has not been uploaded. Gross profit and gross margin cannot be "
                "calculated from selling price alone. Upload supplier purchase records to enable Profit Intelligence."
            ),
            "summary": None,
            "products": [],
            "categories": [],
            "top_revenue_products": top_rev,
            "top_profit_products": [],
            "notes": ["Gross profit excludes operating expenses (rent, payroll, utilities) and is NOT net profit."],
        }

    p_df = pd.DataFrame(
        [
            {
                "sku_id": p.sku_id,
                "product_name": p.product_name,
                "quantity_purchased": float(p.quantity_purchased),
                "unit_cost": float(p.unit_cost),
                "total_cost": float(p.total_cost),
                "is_return": bool(p.is_return),
            }
            for p in purchases
        ]
    )

    purchase_expenditure = float(p_df["total_cost"].sum())

    # Weighted-average unit cost per SKU (net of purchase returns)
    sku_cost_agg = p_df.groupby("sku_id", as_index=False).agg(
        net_qty_purchased=("quantity_purchased", "sum"),
        net_total_cost=("total_cost", "sum"),
    )
    sku_cost_agg["wavg_unit_cost"] = sku_cost_agg.apply(
        lambda r: (r["net_total_cost"] / r["net_qty_purchased"]) if r["net_qty_purchased"] > 0 else None,
        axis=1,
    )
    cost_lookup = dict(zip(sku_cost_agg["sku_id"], sku_cost_agg["wavg_unit_cost"]))

    if sales_df.empty:
        return {
            "profitability_available": False,
            "currency": currency,
            "reason": "Purchase records exist, but no approved sales transactions are loaded yet.",
            "summary": {"purchase_expenditure": round(purchase_expenditure, 2)},
            "products": [],
            "categories": [],
            "top_revenue_products": [],
            "top_profit_products": [],
            "notes": [],
        }

    # Aggregate net sales (includes sales returns & discounts!)
    s_agg = sales_df.groupby(["sku_id", "product_name", "category"], as_index=False).agg(
        net_units_sold=("quantity", "sum"),
        net_sales_revenue=("net_revenue", "sum"),
        discounts=("discount_amount", "sum"),
    )

    products_out: List[Dict[str, Any]] = []
    matched_rev = 0.0
    matched_cogs = 0.0
    unmatched_skus = 0

    for r in s_agg.itertuples(index=False):
        wavg_cost = cost_lookup.get(r.sku_id)
        rev = float(r.net_sales_revenue)
        units = float(r.net_units_sold)
        if wavg_cost is not None and pd.notna(wavg_cost):
            cogs = units * float(wavg_cost)
            gp = rev - cogs
            gm = (gp / rev * 100.0) if rev > 0 else None
            matched_rev += rev
            matched_cogs += cogs
            products_out.append({
                "sku_id": r.sku_id,
                "product_name": r.product_name,
                "category": r.category,
                "net_units_sold": round(units, 2),
                "revenue": round(rev, 2),
                "avg_unit_cost": round(float(wavg_cost), 2),
                "cogs": round(cogs, 2),
                "gross_profit": round(gp, 2),
                "gross_margin_pct": round(gm, 1) if gm is not None else None,
                "cost_matched": True,
            })
        else:
            unmatched_skus += 1
            products_out.append({
                "sku_id": r.sku_id,
                "product_name": r.product_name,
                "category": r.category,
                "net_units_sold": round(units, 2),
                "revenue": round(rev, 2),
                "avg_unit_cost": None,
                "cogs": None,
                "gross_profit": None,
                "gross_margin_pct": None,
                "cost_matched": False,
            })

    total_gp = matched_rev - matched_cogs
    overall_gm = (total_gp / matched_rev * 100.0) if matched_rev > 0 else None
    total_all_rev = float(s_agg["net_sales_revenue"].sum())

    # Category profitability (matched SKUs only, transparently noted)
    matched_df = pd.DataFrame([p for p in products_out if p["cost_matched"]])
    categories_out: List[Dict[str, Any]] = []
    if not matched_df.empty:
        c_agg = matched_df.groupby("category", as_index=False).agg(
            revenue=("revenue", "sum"),
            cogs=("cogs", "sum"),
            gross_profit=("gross_profit", "sum"),
            skus=("sku_id", "count"),
        ).sort_values("gross_profit", ascending=False)
        for c in c_agg.itertuples(index=False):
            gm = (c.gross_profit / c.revenue * 100.0) if c.revenue > 0 else None
            categories_out.append({
                "category": c.category,
                "revenue": round(float(c.revenue), 2),
                "cogs": round(float(c.cogs), 2),
                "gross_profit": round(float(c.gross_profit), 2),
                "gross_margin_pct": round(float(gm), 1) if gm is not None else None,
                "skus_matched": int(c.skus),
            })

    top_rev = sorted(products_out, key=lambda x: x["revenue"], reverse=True)[:10]
    top_profit = sorted(
        [p for p in products_out if p["gross_profit"] is not None],
        key=lambda x: x["gross_profit"],
        reverse=True,
    )[:10]

    notes = [
        "COGS uses weighted-average supplier unit cost per SKU (accounting for sales returns, purchase returns, and discounts where recorded).",
        "Gross profit is NOT net profit — operating expenses (payroll, rent, tax, shipping) are excluded.",
    ]
    if unmatched_skus > 0:
        notes.append(f"{unmatched_skus} sold SKU(s) lacked matching purchase-cost entries and are excluded from gross profit totals.")

    return {
        "profitability_available": matched_rev > 0,
        "currency": currency,
        "summary": {
            "purchase_expenditure": round(purchase_expenditure, 2),
            "total_sales_revenue": round(total_all_rev, 2),
            "cost_matched_revenue": round(matched_rev, 2),
            "cogs": round(matched_cogs, 2),
            "gross_profit": round(total_gp, 2),
            "gross_margin_pct": round(overall_gm, 1) if overall_gm is not None else None,
            "matched_skus": len(products_out) - unmatched_skus,
            "unmatched_skus": unmatched_skus,
        },
        "products": sorted(products_out, key=lambda x: x["revenue"], reverse=True),
        "categories": categories_out,
        "top_revenue_products": top_rev,
        "top_profit_products": top_profit,
        "notes": notes,
    }
