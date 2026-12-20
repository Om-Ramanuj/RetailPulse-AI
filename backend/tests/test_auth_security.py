from __future__ import annotations

from fastapi.testclient import TestClient


def test_invalid_login_rejected(client: TestClient):
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "WrongPassword!"},
    )
    assert r.status_code == 401


def test_unauthenticated_blocked(client: TestClient):
    assert client.get("/api/v1/analytics/overview").status_code == 401
    assert client.get("/api/v1/profit/summary").status_code == 401
    assert client.get("/api/v1/data/uploads").status_code == 401


def test_bootstrap_only_once(client: TestClient, auth_tokens):
    r = client.post(
        "/api/v1/auth/bootstrap",
        json={
            "email": "hacker@example.com",
            "full_name": "Hacker",
            "password": "Password123!",
        },
    )
    assert r.status_code == 409


def test_rbac_manager_restrictions(client: TestClient, auth_tokens):
    mgr = auth_tokens["manager"]
    # Manager cannot upload datasets
    r = client.post(
        "/api/v1/data/upload",
        headers=mgr,
        files={"file": ("a.csv", b"date,item,qty,price\n2025-01-01,Cup,2,5\n", "text/csv")},
    )
    assert r.status_code == 403
    # Manager cannot access financial profit endpoint
    assert client.get("/api/v1/profit/summary", headers=mgr).status_code == 403
    # Manager cannot retrain models
    assert client.post("/api/v1/forecasts/train", headers=mgr).status_code == 403
    # Manager cannot read audit logs
    assert client.get("/api/v1/settings/audit-logs", headers=mgr).status_code == 403
    # Manager CAN read overview & planning
    assert client.get("/api/v1/analytics/overview", headers=mgr).status_code == 200
    assert client.get("/api/v1/planning/workload", headers=mgr).status_code == 200


def test_rbac_finance_restrictions(client: TestClient, auth_tokens):
    fin = auth_tokens["finance"]
    # Finance cannot modify datasets or manage users
    assert client.get("/api/v1/auth/users", headers=fin).status_code == 403
    assert client.post("/api/v1/forecasts/train", headers=fin).status_code == 403
    assert client.post(
        "/api/v1/profit/purchases/upload",
        headers=fin,
        files={"file": ("p.csv", b"purchase_date,product_name,quantity,unit_cost\n2025-01-01,Cup,5,2\n", "text/csv")},
    ).status_code == 403
    # Finance CAN view profit summary
    assert client.get("/api/v1/profit/summary", headers=fin).status_code == 200


def test_owner_can_backup_and_read_audit(client: TestClient, auth_tokens):
    owner = auth_tokens["owner"]
    assert client.get("/api/v1/settings/audit-logs", headers=owner).status_code == 200
    r = client.post("/api/v1/settings/backup", headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["engine"] == "sqlite"
    assert len(client.get("/api/v1/settings/backups", headers=owner).json()) >= 1
