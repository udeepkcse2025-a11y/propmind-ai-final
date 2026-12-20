"""Phase 5 & 6 QA Suite: E2E workflows, security checks, and data integrity."""

import io
import uuid

from fastapi.testclient import TestClient
from PIL import Image


def _make_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color="teal").save(buf, format="PNG")
    return buf.getvalue()


def _register_and_login(client: TestClient, email: str, role: str = "OWNER", lang: str = "en") -> dict[str, str]:
    client.post(
        "/api/auth/register",
        json={
            "full_name": "QA User",
            "email": email,
            "phone_number": "+91-9800600001",
            "password": "StrongPassword123",
            "role": role,
            "preferred_language": lang,
        },
    )
    tok = client.post("/api/auth/login", json={"email": email, "password": "StrongPassword123"}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_qa_security_sqli_malformed_ids_and_secret_non_exposure(client: TestClient) -> None:
    """Verify SQLi-like inputs, malformed UUIDs, sensitive field non-exposure, and bad uploads."""
    owner = _register_and_login(client, "qa.sec.owner@propmind.com")
    prop = client.post(
        "/api/properties",
        json={
            "property_name": "Safe Towers",
            "property_type": "APARTMENT",
            "address": "1 Safe Rd",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "postal_code": "600001",
            "total_floors": 3,
        },
        headers=owner,
    ).json()
    unit = client.post(
        f"/api/properties/{prop['id']}/units",
        json={"unit_number": "S-1", "floor_number": 1, "bedrooms": 2, "bathrooms": 2, "area_sqft": 1000},
        headers=owner,
    ).json()
    tenant_rec = client.post(
        "/api/tenants",
        json={"full_name": "Safe Tenant", "email": "qa.sec.tenant@propmind.com", "unit_id": unit["id"], "temporary_password": "TenantPassword123"},
        headers=owner,
    ).json()
    assert "hashed_password" not in str(tenant_rec)
    t_tok = client.post("/api/auth/login", json={"email": "qa.sec.tenant@propmind.com", "password": "TenantPassword123"}).json()["access_token"]
    tenant = {"Authorization": f"Bearer {t_tok}"}

    # SQL injection-like strings must be safely stored as literal text, never executed
    sqli_title = "'; DROP TABLE complaints; --"
    c_res = client.post(
        "/api/complaints",
        json={"title": sqli_title, "description": "Testing literal parameterized storage.", "category": "OTHER"},
        headers=tenant,
    )
    assert c_res.status_code == 201
    assert c_res.json()["title"] == sqli_title

    # Owner complaint listing still works and leaks no password hashes
    owner_list = client.get("/api/owner/complaints", headers=owner)
    assert owner_list.status_code == 200
    assert "hashed_password" not in owner_list.text

    # Malformed UUIDs return 422 cleanly (not 500)
    assert client.get("/api/complaints/not-a-uuid", headers=tenant).status_code == 422
    assert client.get("/api/owner/complaints/not-a-uuid", headers=owner).status_code == 422
    assert client.get("/api/owner/insights/clusters/not-a-uuid", headers=owner).status_code == 422
    assert client.get(f"/api/owner/complaints/{uuid.uuid4()}", headers=owner).status_code == 404

    # Invalid file upload rejected (SVG disguised as PNG)
    bad_up = client.post(
        f"/api/complaints/{c_res.json()['id']}/attachments",
        files={"file": ("evil.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml")},
        headers=tenant,
    )
    assert bad_up.status_code == 400

    # Valid PNG upload works and is inaccessible without auth
    ok_up = client.post(
        f"/api/complaints/{c_res.json()['id']}/attachments",
        files={"file": ("ok.png", _make_png(), "image/png")},
        headers=tenant,
    )
    assert ok_up.status_code == 201
    aid = ok_up.json()["id"]
    assert client.get(f"/api/complaints/{c_res.json()['id']}/attachments/{aid}").status_code == 401
