from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

from app.core.currency import detect_dataset_currency, resolve_effective_currency


def test_currency_detection_and_unknown_fallback():
    dmart_df = pd.DataFrame({
        "invoice_no": ["DM-1"],
        "product_name": ["Kaju Katli 500g"],
        "mrp": [500.0],
        "selling_price": [450.0],
        "quantity": [2],
    })
    cur, conf, _ = detect_dataset_currency(dmart_df, filename="dmart_sales.csv")
    assert cur == "INR"
    assert conf >= 0.5

    uci_df = pd.DataFrame({
        "InvoiceNo": ["536365"],
        "StockCode": ["85123A"],
        "Country": ["United Kingdom"],
        "UnitPrice": [2.55],
        "Quantity": [6],
    })
    cur_u, _, _ = detect_dataset_currency(uci_df, filename="uci_online_retail.xlsx")
    assert cur_u == "GBP"

    unk_df = pd.DataFrame({"date": ["2025-01-01"], "item": ["Widget"], "qty": [5], "price": [10.0]})
    cur_unk, conf_unk, _ = detect_dataset_currency(unk_df, filename="sales.csv")
    assert cur_unk == "UNKNOWN"
    assert conf_unk == 0.0

    resolved = resolve_effective_currency("UNKNOWN", False)
    assert resolved["currency"] == "UNKNOWN"
    assert resolved["currency_warning"] is not None


def test_multi_tenant_isolation_and_invite_flow(client: TestClient, auth_tokens):
    # 1. Register a second independent business ("DMart" and "Reliance" isolation)
    r_dmart = client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "DMart",
            "email": "owner@dmart-test.com",
            "full_name": "DMart Owner",
            "password": "StrongPassword123!",
            "country": "India",
            "state_region": "Gujarat",
            "city": "Vadodara",
            "currency": "INR",
            "timezone_name": "Asia/Kolkata",
        },
    )
    assert r_dmart.status_code == 201, r_dmart.text
    dmart_data = r_dmart.json()
    dmart_hdr = {"Authorization": f"Bearer {dmart_data['access_token']}"}
    dmart_tenant_id = dmart_data["user"]["tenant_id"]

    # Registering another business with the SAME name "DMart" must create a DIFFERENT tenant!
    r_dmart_clone = client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "DMart",
            "email": "imposter@other.com",
            "full_name": "Other User",
            "password": "StrongPassword123!",
        },
    )
    assert r_dmart_clone.status_code == 201, r_dmart_clone.text
    clone_data = r_dmart_clone.json()
    assert clone_data["user"]["tenant_id"] != dmart_tenant_id
    clone_hdr = {"Authorization": f"Bearer {clone_data['access_token']}"}

    # 2. Create a branch for DMart and verify clone cannot access it
    b_res = client.post(
        "/api/v1/settings/branches",
        headers=dmart_hdr,
        json={"branch_code": "VAD01", "name": "Vadodara Alkapuri", "city": "Vadodara"},
    )
    assert b_res.status_code == 201, b_res.text
    branch_id = b_res.json()["id"]

    # Clone cannot query DMart's branch
    cross_branch = client.get(f"/api/v1/analytics/overview?branch_id={branch_id}", headers=clone_hdr)
    assert cross_branch.status_code == 404

    # 3. DMart uploads sales; Clone & Tenant 1 must NOT see DMart's data
    csv_bytes = (
        b"invoice_no,invoice_date,product_id,product_name,category,quantity,mrp,selling_price\n"
        b"INV1,2025-10-15,SW01,Kaju Katli 500g,Sweets,10,500,480\n"
        b"INV2,2025-10-16,SW02,Motichoor Laddu,Sweets,8,300,290\n"
    )
    up = client.post(
        f"/api/v1/data/upload?branch_id={branch_id}",
        headers=dmart_hdr,
        files={"file": ("dmart_vadodara.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201, up.text
    up_id = up.json()["uploaded_file"]["id"]
    assert up.json()["uploaded_file"]["detected_currency"] == "INR"

    # Cross-tenant report access blocked
    assert client.get(f"/api/v1/data/uploads/{up_id}/report", headers=clone_hdr).status_code == 404

    # Clean & approve in DMart
    clean = client.post(
        f"/api/v1/data/uploads/{up_id}/mapping",
        headers=dmart_hdr,
        json={
            "mapping": {
                "transaction_id": "invoice_no",
                "transaction_datetime": "invoice_date",
                "sku_id": "product_id",
                "product_name": "product_name",
                "category": "category",
                "quantity": "quantity",
                "unit_price": "selling_price",
            },
            "currency_code": "INR",
            "currency_confirmed": True,
        },
    )
    assert clean.status_code == 200, clean.text

    app_res = client.post(
        f"/api/v1/data/uploads/{up_id}/approve",
        headers=dmart_hdr,
        json={"mode": "append", "branch_id": branch_id, "currency_code": "INR", "currency_confirmed": True},
    )
    assert app_res.status_code == 200, app_res.text

    # DMart overview has data in INR; Clone overview has NO data and UNKNOWN currency
    dm_ov = client.get("/api/v1/analytics/overview", headers=dmart_hdr).json()
    assert dm_ov["has_data"] is True
    assert dm_ov["currency"] == "INR"

    cl_ov = client.get("/api/v1/analytics/overview", headers=clone_hdr).json()
    assert cl_ov["has_data"] is False
    assert cl_ov["currency"] == "UNKNOWN"

    # 4. Invite-based onboarding adds user strictly to DMart tenant
    inv = client.post(
        "/api/v1/auth/invites",
        headers=dmart_hdr,
        json={"email": "mgr@dmart-test.com", "role": "MANAGER", "branch_id": branch_id},
    )
    assert inv.status_code == 201, inv.text
    inv_token = inv.json()["invite_token"]

    acc = client.post(
        "/api/v1/auth/accept-invite",
        json={"invite_token": inv_token, "full_name": "DMart Manager", "password": "MgrPassword123!"},
    )
    assert acc.status_code == 201, acc.text
    assert acc.json()["user"]["tenant_id"] == dmart_tenant_id
    assert acc.json()["user"]["role"] == "MANAGER"
