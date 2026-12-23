from __future__ import annotations

from fastapi.testclient import TestClient


def test_fresh_dmart_uci_switching_deletion_and_isolation(client: TestClient, auth_tokens):
    # 1. Register Retailer A (DMart India) & Retailer B (UCI UK)
    r_a = client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "DMart Fresh Test",
            "email": "dmart_fresh@example.com",
            "full_name": "DMart Owner",
            "password": "StrongPassword123!",
            "country": "India",
            "state_region": "Gujarat",
            "city": "Vadodara",
        },
    )
    assert r_a.status_code == 201, r_a.text
    hdr_a = {"Authorization": f"Bearer {r_a.json()['access_token']}"}
    tenant_a = r_a.json()["user"]["tenant_id"]

    # Duplicate email registration must fail with 409
    r_dup = client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "Another Store",
            "email": "dmart_fresh@example.com",
            "full_name": "Dup User",
            "password": "StrongPassword123!",
            "country": "India",
        },
    )
    assert r_dup.status_code == 409

    # Initial unknown currency for new retailer with no confirmed currency
    ov_empty = client.get("/api/v1/analytics/overview", headers=hdr_a).json()
    assert ov_empty["currency"] == "UNKNOWN"
    assert ov_empty["currency_warning"] is not None

    # 2. Upload DMart dataset for Retailer A -> INR
    dmart_csv = (
        b"invoice_no,invoice_date,invoice_time,product_id,product_name,category,quantity,mrp,selling_price\n"
        b"DM01-1,2025-10-01,09:30:00,SKU1,Kaju Katli 500g,Sweets,5,500,480\n"
        b"DM01-2,2025-10-02,11:00:00,SKU2,Basmati Rice 5kg,Grocery,4,650,620\n"
    )
    up_dm = client.post(
        "/api/v1/data/upload",
        headers=hdr_a,
        files={"file": ("dmart_sales.csv", dmart_csv, "text/csv")},
    )
    assert up_dm.status_code == 201, up_dm.text
    up_dm_id = up_dm.json()["uploaded_file"]["id"]
    assert up_dm.json()["uploaded_file"]["detected_currency"] == "INR"

    clean_dm = client.post(
        f"/api/v1/data/uploads/{up_dm_id}/mapping",
        headers=hdr_a,
        json={
            "mapping": {
                "transaction_id": "invoice_no",
                "transaction_datetime": "invoice_date",
                "transaction_time": "invoice_time",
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
    assert clean_dm.status_code == 200, clean_dm.text
    app_dm = client.post(
        f"/api/v1/data/uploads/{up_dm_id}/approve",
        headers=hdr_a,
        json={"mode": "append", "currency_code": "INR", "currency_confirmed": True},
    )
    assert app_dm.status_code == 200, app_dm.text
    ver_dm_id = app_dm.json()["id"]

    # Verify Overview, Product Intelligence, and Forecast currency == INR
    assert client.get("/api/v1/analytics/overview", headers=hdr_a).json()["currency"] == "INR"
    assert client.get("/api/v1/analytics/products", headers=hdr_a).json()["currency"] == "INR"
    assert client.get("/api/v1/forecasts/results?horizon=daily", headers=hdr_a).json()["currency"] == "INR"

    # 3. Switch dataset / upload UCI dataset for Retailer B -> GBP (isolated from A!)
    r_b = client.post(
        "/api/v1/auth/register-business",
        json={
            "business_name": "UK Demo Store",
            "email": "uci_fresh@example.com",
            "full_name": "UK Owner",
            "password": "StrongPassword123!",
            "country": "United Kingdom",
        },
    )
    assert r_b.status_code == 201
    hdr_b = {"Authorization": f"Bearer {r_b.json()['access_token']}"}
    assert r_b.json()["user"]["tenant_id"] != tenant_a

    uci_csv = (
        b"InvoiceNo,StockCode,Description,Quantity,InvoiceDate,UnitPrice,Country\n"
        b"536365,85123A,WHITE HANGING HEART T-LIGHT HOLDER,6,2010-12-01 08:26:00,2.55,United Kingdom\n"
        b"536366,22633,HAND WARMER UNION JACK,6,2010-12-01 08:28:00,1.85,United Kingdom\n"
    )
    up_uci = client.post(
        "/api/v1/data/upload",
        headers=hdr_b,
        files={"file": ("uci_retail.csv", uci_csv, "text/csv")},
    )
    assert up_uci.status_code == 201
    up_uci_id = up_uci.json()["uploaded_file"]["id"]
    assert up_uci.json()["uploaded_file"]["detected_currency"] == "GBP"

    client.post(
        f"/api/v1/data/uploads/{up_uci_id}/mapping",
        headers=hdr_b,
        json={
            "mapping": {
                "transaction_id": "InvoiceNo",
                "transaction_datetime": "InvoiceDate",
                "sku_id": "StockCode",
                "product_name": "Description",
                "quantity": "Quantity",
                "unit_price": "UnitPrice",
            },
            "currency_code": "GBP",
            "currency_confirmed": True,
        },
    )
    client.post(
        f"/api/v1/data/uploads/{up_uci_id}/approve",
        headers=hdr_b,
        json={"mode": "append", "currency_code": "GBP", "currency_confirmed": True},
    )

    assert client.get("/api/v1/analytics/overview", headers=hdr_b).json()["currency"] == "GBP"
    # Retailer A is still INR!
    assert client.get("/api/v1/analytics/overview", headers=hdr_a).json()["currency"] == "INR"

    # 4. Switch dataset currency on Retailer A version -> USD -> back to INR
    sw = client.patch(
        f"/api/v1/data/versions/{ver_dm_id}/currency?currency_code=USD&currency_confirmed=true",
        headers=hdr_a,
    )
    assert sw.status_code == 200
    assert client.get("/api/v1/analytics/overview", headers=hdr_a).json()["currency"] == "USD"

    # 5. Owner deletion & RBAC + tenant isolation checks
    # Manager & Finance cannot delete
    assert client.delete(f"/api/v1/data/uploads/{up_dm_id}", headers=auth_tokens["manager"]).status_code == 403
    assert client.delete(f"/api/v1/data/uploads/{up_dm_id}", headers=auth_tokens["finance"]).status_code == 403
    # Retailer B cannot delete Retailer A's upload
    assert client.delete(f"/api/v1/data/uploads/{up_dm_id}", headers=hdr_b).status_code == 404

    # Owner A deletes their approved upload cleanly (no FK constraint error!)
    del_res = client.delete(f"/api/v1/data/uploads/{up_dm_id}", headers=hdr_a)
    assert del_res.status_code == 200, del_res.text
    assert del_res.json()["deleted_sales_rows"] == 2
    assert client.get("/api/v1/analytics/overview", headers=hdr_a).json()["has_data"] is False
    # Retailer B's data is untouched
    assert client.get("/api/v1/analytics/overview", headers=hdr_b).json()["has_data"] is True


def test_persistent_blob_recovery_when_local_disk_wiped(client: TestClient, auth_tokens):
    """Simulate Render ephemeral container restart by deleting local disk file after upload."""
    from pathlib import Path
    from app.core.database import get_db
    from app.main import app
    from app.models.entities import UploadedFile

    csv_bytes = (
        b"invoice_date,product_name,quantity,selling_price\n"
        b"2025-11-01,Test Sweet Box,3,250\n"
    )
    up = client.post(
        "/api/v1/data/upload",
        headers=auth_tokens["owner"],
        files={"file": ("ephemeral_test.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 201, up.text
    up_id = up.json()["uploaded_file"]["id"]

    # Delete the raw file from local disk to simulate Render restart
    db_gen = app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        row = db.query(UploadedFile).filter(UploadedFile.id == up_id).first()
        assert row is not None
        Path(row.stored_path).unlink(missing_ok=True)
    finally:
        db.close()

    # Cleaning & approval must still succeed by restoring from uploaded_file_blobs!
    clean = client.post(
        f"/api/v1/data/uploads/{up_id}/mapping",
        headers=auth_tokens["owner"],
        json={
            "mapping": {
                "transaction_datetime": "invoice_date",
                "product_name": "product_name",
                "quantity": "quantity",
                "unit_price": "selling_price",
            },
            "currency_code": "INR",
            "currency_confirmed": True,
        },
    )
    assert clean.status_code == 200, clean.text
    assert clean.json()["valid_rows"] == 1

    # Also delete staged file from disk before approval
    db_gen = app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        row = db.query(UploadedFile).filter(UploadedFile.id == up_id).first()
        assert row is not None and row.staged_path
        Path(row.staged_path).unlink(missing_ok=True)
    finally:
        db.close()

    app_res = client.post(
        f"/api/v1/data/uploads/{up_id}/approve",
        headers=auth_tokens["owner"],
        json={"mode": "append", "currency_code": "INR", "currency_confirmed": True},
    )
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["row_count"] == 1
