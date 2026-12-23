from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from app.services.ingestion import clean_sales_dataframe


def test_cleaning_detects_inconsistencies_and_unmapped_cols():
    df = pd.DataFrame({
        "invoice_date": ["2025-10-01", "2025-10-02", "2025-10-03"],
        "invoice_time": ["10:15:00", "14:30:00", "18:45:00"],
        "product_name": ["kaju katli", "Kaju  Katli", "KAJU KATLI"],
        "category": ["sweets", "Sweets", "SWEETS"],
        "quantity": [2, 3, 1],
        "unit_price": [500, 500, 500],
        "unused_notes": ["a", "b", "c"],
    })
    res = clean_sales_dataframe(
        df,
        mapping={
            "transaction_datetime": "invoice_date",
            "transaction_time": "invoice_time",
            "product_name": "product_name",
            "category": "category",
            "quantity": "quantity",
            "unit_price": "unit_price",
        },
    )
    assert res["valid_rows"] == 3
    assert res["available_granularity"] == "hourly"
    steps = {log["step"] for log in res["cleaning_logs"]}
    assert "combine_date_time" in steps
    assert "normalize_product_names" in steps
    assert "normalize_categories" in steps
    assert "unmapped_columns" in steps


def test_public_calendar_festival_impact_and_manuals(client: TestClient, auth_tokens):
    # Update Tenant 1 settings to India / Gujarat / Vadodara
    upd = client.put(
        "/api/v1/settings/store",
        headers=auth_tokens["owner"],
        json={
            "business_name": "Vadodara Sweets",
            "country": "India",
            "region": "Gujarat",
            "city": "Vadodara",
            "currency": "INR",
            "currency_confirmed": True,
            "timezone_name": "Asia/Kolkata",
            "retail_category": "sweets_bakery",
        },
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["city"] == "Vadodara"

    cal = client.get("/api/v1/calendar/public-events?year=2025", headers=auth_tokens["owner"])
    assert cal.status_code == 200, cal.text
    cal_data = cal.json()
    assert cal_data["country_code"] == "IN"
    assert cal_data["region_code"] == "GJ"
    assert len(cal_data["events"]) > 0
    assert len(cal_data["sources"]) > 0

    fest = client.get("/api/v1/calendar/festival-impact", headers=auth_tokens["owner"])
    assert fest.status_code == 200, fest.text

    # Manuals list & PDF download
    m_list = client.get("/api/v1/manuals", headers=auth_tokens["owner"])
    assert m_list.status_code == 200
    keys = {m["key"] for m in m_list.json()}
    assert {"grocery_fmcg", "sweets_bakery", "clothing_fashion", "electronics", "pharmacy"}.issubset(keys)

    for k in ("sweets_bakery", "pharmacy"):
        pdf_res = client.get(f"/api/v1/manuals/{k}/pdf", headers=auth_tokens["owner"])
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"] == "application/pdf"
        assert pdf_res.content[:4] == b"%PDF"
