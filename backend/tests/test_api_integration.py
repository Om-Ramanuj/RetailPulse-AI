from __future__ import annotations

import io
from datetime import datetime, timedelta

import pandas as pd
from fastapi.testclient import TestClient


def _build_sample_sales_csv(days: int = 60, with_time: bool = False) -> bytes:
    rows = []
    start = datetime(2025, 1, 1, 9, 0)
    for d in range(days):
        dt = start + timedelta(days=d)
        dow = dt.weekday()
        mult = 1.4 if dow in (4, 5) else 1.0
        for h_offset in ([0, 4, 8] if with_time else [0]):
            ts = (dt + timedelta(hours=h_offset)).strftime("%Y-%m-%d %H:%M:%S" if with_time else "%Y-%m-%d")
            rows.append({
                "InvoiceNo": f"INV-{d}-{h_offset}",
                "InvoiceDate": ts,
                "StockCode": "SKU-TEA",
                "Description": "Organic Green Tea",
                "Category": "Beverages",
                "Quantity": int(round(10 * mult)),
                "UnitPrice": 6.50,
            })
            rows.append({
                "InvoiceNo": f"INV-{d}-{h_offset}",
                "InvoiceDate": ts,
                "StockCode": "SKU-MUG",
                "Description": "Stoneware Mug",
                "Category": "Homeware",
                "Quantity": int(round(6 * mult)),
                "UnitPrice": 12.00,
            })
    # Add one new SKU with only 3 active days (must show Insufficient History!)
    for d in range(3):
        rows.append({
            "InvoiceNo": f"INV-NEW-{d}",
            "InvoiceDate": (start + timedelta(days=days - 1 - d)).strftime("%Y-%m-%d %H:%M:%S" if with_time else "%Y-%m-%d"),
            "StockCode": "SKU-NEW",
            "Description": "Limited Candle",
            "Category": "Homeware",
            "Quantity": 2,
            "UnitPrice": 15.00,
        })
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8")


def test_full_end_to_end_pipeline(client: TestClient, auth_tokens):
    owner = auth_tokens["owner"]
    mgr = auth_tokens["manager"]
    fin = auth_tokens["finance"]

    # 1. Empty upload rejected
    r_empty = client.post(
        "/api/v1/data/upload",
        headers=owner,
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert r_empty.status_code == 400

    # 2. Upload valid daily-only CSV (no timestamps)
    csv_bytes = _build_sample_sales_csv(days=50, with_time=False)
    r_up = client.post(
        "/api/v1/data/upload",
        headers=owner,
        files={"file": ("sales_daily.csv", csv_bytes, "text/csv")},
    )
    assert r_up.status_code == 201, r_up.text
    up_id = r_up.json()["uploaded_file"]["id"]
    pm = r_up.json()["proposed_mapping"]
    assert pm["transaction_datetime"]["source_column"] == "InvoiceDate"
    assert pm["unit_price"]["source_column"] == "UnitPrice"

    # Confirm mapping & run cleaning
    mapping = {k: v["source_column"] for k, v in pm.items()}
    r_clean = client.post(
        f"/api/v1/data/uploads/{up_id}/mapping",
        headers=owner,
        json={"mapping": mapping, "deduplicate_exact": True},
    )
    assert r_clean.status_code == 200, r_clean.text
    assert r_clean.json()["available_granularity"] == "daily"
    assert r_clean.json()["valid_rows"] > 0

    # Approve dataset
    r_app = client.post(
        f"/api/v1/data/uploads/{up_id}/approve",
        headers=owner,
        json={"mode": "replace"},
    )
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["version_number"] >= 1

    # Duplicate import detection
    r_dup = client.post(
        "/api/v1/data/upload",
        headers=owner,
        files={"file": ("sales_daily_copy.csv", csv_bytes, "text/csv")},
    )
    assert r_dup.status_code == 201
    assert r_dup.json()["duplicate_import_detected"] is True
    # Clean up duplicate staging upload
    client.delete(f"/api/v1/data/uploads/{r_dup.json()['uploaded_file']['id']}", headers=owner)

    # 3. Overview & Product Intelligence
    ov = client.get("/api/v1/analytics/overview", headers=mgr)
    assert ov.status_code == 200
    assert ov.json()["has_data"] is True
    assert ov.json()["has_timestamps"] is False

    prods = client.get("/api/v1/analytics/products", headers=mgr)
    assert prods.status_code == 200
    items = {p["sku_id"]: p for p in prods.json()["items"]}
    assert items["SKU-TEA"]["intelligence_score"] is not None
    assert items["SKU-NEW"]["score_status"] == "Insufficient History"
    assert items["SKU-NEW"]["intelligence_score"] is None

    # 4. Profit Intelligence BEFORE purchase costs MUST be unavailable
    pf_empty = client.get("/api/v1/profit/summary", headers=fin)
    assert pf_empty.status_code == 200
    assert pf_empty.json()["profitability_available"] is False

    # 5. Train models & check horizons (hourly MUST be skipped without timestamps!)
    r_tr = client.post("/api/v1/forecasts/train", headers=owner)
    assert r_tr.status_code == 200, r_tr.text
    tr_data = r_tr.json()
    assert "daily" in tr_data["horizons_generated"]
    assert "weekly" in tr_data["horizons_generated"]
    assert "monthly" in tr_data["horizons_generated"]
    assert "hourly" not in tr_data["horizons_generated"]

    hr_res = client.get("/api/v1/forecasts/results?horizon=hourly", headers=mgr)
    assert hr_res.status_code == 200
    assert hr_res.json()["available"] is False

    daily_res = client.get("/api/v1/forecasts/results?horizon=daily", headers=mgr)
    assert daily_res.status_code == 200
    assert len(daily_res.json()["items"]) == 30

    # Reliability checks
    rel = client.get("/api/v1/forecasts/reliability", headers=mgr)
    assert rel.status_code == 200
    assert any(c["id"] == "stockouts" and c["status"] == "warning" for c in rel.json()["checks"])

    # 6. Calendar patterns & event management
    pat = client.get("/api/v1/calendar/patterns", headers=mgr)
    assert pat.status_code == 200
    assert pat.json()["has_data"] is True

    ev = client.post(
        "/api/v1/calendar/events",
        headers=owner,
        json={
            "event_date": "2025-02-20",
            "title": "Store Inventory Day",
            "event_type": "closure",
            "is_store_closed": True,
        },
    )
    assert ev.status_code == 201
    cal_m = client.get("/api/v1/calendar/month?year=2025&month=2", headers=mgr)
    assert cal_m.status_code == 200
    day20 = next(d for d in cal_m.json()["days"] if d["day"] == 20)
    assert day20["workload"] == "closed"

    # 7. Employee Planning (traffic proxy, no invented headcount)
    wl = client.get("/api/v1/planning/workload", headers=mgr)
    assert wl.status_code == 200
    assert wl.json()["metric_label"] == "Transaction Traffic Proxy"
    assert wl.json()["has_timestamps"] is False
    sh = client.post(
        "/api/v1/planning/shifts",
        headers=mgr,
        json={
            "employee_name": "Alex Rivera",
            "shift_date": "2025-02-21",
            "start_hour": 9,
            "end_hour": 17,
            "status": "scheduled",
        },
    )
    assert sh.status_code == 201

    # 8. Upload purchase costs & verify Profit Intelligence calculates accurate COGS / Gross Profit
    p_csv = (
        "purchase_date,supplier_invoice,sku_id,product_name,quantity_purchased,unit_cost\n"
        "2025-01-01,SUP-1,SKU-TEA,Organic Green Tea,500,3.00\n"
        "2025-01-01,SUP-1,SKU-MUG,Stoneware Mug,300,5.00\n"
    ).encode("utf-8")
    r_p = client.post(
        "/api/v1/profit/purchases/upload",
        headers=owner,
        files={"file": ("purchases.csv", p_csv, "text/csv")},
    )
    assert r_p.status_code == 201, r_p.text

    pf_ok = client.get("/api/v1/profit/summary", headers=fin)
    assert pf_ok.status_code == 200
    summary = pf_ok.json()["summary"]
    assert pf_ok.json()["profitability_available"] is True
    assert summary["gross_profit"] > 0
    assert summary["gross_margin_pct"] > 0
    assert summary["unmatched_skus"] == 1  # SKU-NEW has no purchase cost!
