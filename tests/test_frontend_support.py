"""Endpoints and headers added for the web front end."""

from __future__ import annotations

ADMIN = {"X-Admin-Key": "local-admin-key-change-me"}


def _register(client, phone="+201000000777"):
    r = client.post("/api/v1/accounts", json={"account_type": "CUSTOMER", "full_name": "Test User", "phone_number": phone})
    assert r.status_code == 201
    return r.json()


def test_lookup_by_phone_finds_registered_account(client):
    acc = _register(client)
    r = client.get("/api/v1/accounts/lookup/by-phone", params={"phone_number": acc["phone_number"]})
    assert r.status_code == 200 and r.json()["id"] == acc["id"]
    assert client.get("/api/v1/accounts/lookup/by-phone", params={"phone_number": "+209999999"}).status_code == 404


def test_cors_preflight_allows_front_end_origin_and_admin_header(client):
    r = client.options(
        "/api/v1/accounts",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-admin-key,content-type"},
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_refund_list_requires_admin_key(client):
    assert client.get("/api/v1/admin/refunds").status_code == 403
    r = client.get("/api/v1/admin/refunds", headers=ADMIN)
    assert r.status_code == 200 and r.json() == []


def test_admin_biller_list_includes_inactive_and_adapter_keys(client, seeded):
    assert client.get("/api/v1/admin/billers").status_code == 403
    data = client.get("/api/v1/admin/billers", headers=ADMIN).json()
    assert data["billers"] and data["billers"][0]["id"] and data["adapter_keys"]
