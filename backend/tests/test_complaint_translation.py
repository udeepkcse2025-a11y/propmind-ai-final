"""Tests for tenant-to-owner complaint translation."""

import json
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.main import app
from app.models.complaint import Complaint, ComplaintTranslationStatus
from app.routers.complaints import get_complaint_translator_provider
from app.services.ai_provider import AIProviderError
from app.services.complaint_translator import (
    ComplaintTranslationResult,
    DisabledComplaintTranslatorProvider,
    GeminiComplaintTranslatorProvider,
)


class _RecordingFakeTranslator:
    def __init__(self, outcome: ComplaintTranslationResult | Exception) -> None:
        self._outcome = outcome
        self.calls: list[dict[str, str | None]] = []

    async def translate_complaint(
        self,
        *,
        title: str,
        description: str,
        source_language: str | None,
        target_language: str,
    ) -> ComplaintTranslationResult:
        self.calls.append(
            {
                "title": title,
                "description": description,
                "source_language": source_language,
                "target_language": target_language,
            }
        )
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


def _register_owner(client: TestClient, email: str, preferred_language: str) -> dict[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Owner",
            "email": email,
            "phone_number": "+91-9876533001",
            "password": "StrongPassword123",
            "role": "OWNER",
            "preferred_language": preferred_language,
        },
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword123"},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _setup_tenant_and_complaint(
    client: TestClient,
    owner_headers: dict[str, str],
    *,
    tenant_email: str,
    tenant_language: str,
    title: str,
    description: str,
    category: str = "DRAINAGE",
) -> tuple[dict[str, object], dict[str, str]]:
    prop = client.post(
        "/api/properties",
        json={
            "property_name": "Trans Manor",
            "property_type": "APARTMENT",
            "address": "1 Main St",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "postal_code": "600001",
            "total_floors": 3,
        },
        headers=owner_headers,
    ).json()
    unit = client.post(
        f"/api/properties/{prop['id']}/units",
        json={
            "unit_number": "A-101",
            "floor_number": 1,
            "bedrooms": 2,
            "bathrooms": 2,
            "area_sqft": 1000,
        },
        headers=owner_headers,
    ).json()
    client.post(
        "/api/tenants",
        json={
            "full_name": "Tenant",
            "email": tenant_email,
            "preferred_language": tenant_language,
            "unit_id": unit["id"],
            "temporary_password": "TenantPassword123",
        },
        headers=owner_headers,
    )
    token = client.post(
        "/api/auth/login",
        json={"email": tenant_email, "password": "TenantPassword123"},
    ).json()["access_token"]
    tenant_headers = {"Authorization": f"Bearer {token}"}
    complaint = client.post(
        "/api/complaints",
        json={
            "title": title,
            "description": description,
            "category": category,
            "preferred_language": tenant_language,
        },
        headers=tenant_headers,
    )
    assert complaint.status_code == 201, complaint.text
    return complaint.json(), tenant_headers


def test_translate_success_preserves_original_and_sets_done(
    client: TestClient,
    db_session: Session,
) -> None:
    """Success path saves owner_language_* and DONE without altering original text."""
    owner_headers = _register_owner(client, "tx.owner1@propmind.com", "ta")
    c, _ = _setup_tenant_and_complaint(
        client,
        owner_headers,
        tenant_email="tx.t1@propmind.com",
        tenant_language="te",
        title="బాత్రూమ్ డ్రైన్ జామ్",
        description="A-101 లో బాత్రూమ్ డ్రైన్ మూసుకుపోయింది.",
    )
    fake = _RecordingFakeTranslator(
        ComplaintTranslationResult(
            translated_title="குளியலறை வடிகால் அடைப்பு",
            translated_description="A-101 இல் குளியலறை வடிகால் அடைத்துள்ளது.",
            target_language="ta",
        )
    )
    app.dependency_overrides[get_complaint_translator_provider] = lambda: fake
    try:
        res = client.post(
            f"/api/owner/complaints/{c['id']}/translate",
            headers=owner_headers,
        )
    finally:
        app.dependency_overrides.pop(get_complaint_translator_provider, None)

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["translation_status"] == "DONE"
    assert body["owner_language_code"] == "ta"
    assert body["owner_language_title"] == "குளியலறை வடிகால் அடைப்பு"
    assert body["owner_language_description"] == "A-101 இல் குளியலறை வடிகால் அடைத்துள்ளது."
    assert body["title"] == "బాత్రూమ్ డ్రైన్ జామ్"
    assert body["description"] == "A-101 లో బాత్రూమ్ డ్రైన్ మూసుకుపోయింది."
    assert len(fake.calls) == 1

    # Persisted on row
    row = db_session.execute(select(Complaint).where(Complaint.id == uuid.UUID(c["id"]))).scalar_one()
    assert row.translation_status == ComplaintTranslationStatus.DONE


def test_same_language_skipped_without_provider_call(client: TestClient) -> None:
    """When tenant and owner share a language, status is SKIPPED and provider is never called."""
    owner_headers = _register_owner(client, "tx.owner2@propmind.com", "en")
    c, _ = _setup_tenant_and_complaint(
        client,
        owner_headers,
        tenant_email="tx.t2@propmind.com",
        tenant_language="en",
        title="Drain blocked",
        description="Bathroom drain is blocked.",
    )
    fake = _RecordingFakeTranslator(
        ComplaintTranslationResult("X", "Y", "en")
    )
    app.dependency_overrides[get_complaint_translator_provider] = lambda: fake
    try:
        res = client.post(
            f"/api/owner/complaints/{c['id']}/translate",
            headers=owner_headers,
        )
    finally:
        app.dependency_overrides.pop(get_complaint_translator_provider, None)

    assert res.status_code == 200
    assert res.json()["translation_status"] == "SKIPPED"
    assert fake.calls == []


def test_ai_disabled_skipped_and_provider_error_failed_with_rbac(client: TestClient) -> None:
    """AI disabled -> SKIPPED; provider error -> FAILED; retry enforces 401/403/404."""
    owner_a = _register_owner(client, "tx.owner3@propmind.com", "en")
    owner_b = _register_owner(client, "tx.owner4@propmind.com", "en")
    c, tenant_headers = _setup_tenant_and_complaint(
        client,
        owner_a,
        tenant_email="tx.t3@propmind.com",
        tenant_language="ta",
        title="வடிகால் அடைப்பு",
        description="தண்ணீர் தேங்கியுள்ளது.",
    )

    # Disabled -> SKIPPED
    app.dependency_overrides[get_complaint_translator_provider] = lambda: DisabledComplaintTranslatorProvider()
    try:
        r_dis = client.post(f"/api/owner/complaints/{c['id']}/translate", headers=owner_a)
        assert r_dis.status_code == 200
        assert r_dis.json()["translation_status"] == "SKIPPED"
    finally:
        app.dependency_overrides.pop(get_complaint_translator_provider, None)

    # Provider error -> FAILED (does NOT crash endpoint)
    failing = _RecordingFakeTranslator(AIProviderError("boom"))
    app.dependency_overrides[get_complaint_translator_provider] = lambda: failing
    try:
        r_fail = client.post(f"/api/owner/complaints/{c['id']}/translate", headers=owner_a)
        assert r_fail.status_code == 200
        assert r_fail.json()["translation_status"] == "FAILED"
    finally:
        app.dependency_overrides.pop(get_complaint_translator_provider, None)

    # RBAC / isolation
    assert client.post(f"/api/owner/complaints/{c['id']}/translate").status_code == 401
    assert client.post(f"/api/owner/complaints/{c['id']}/translate", headers=tenant_headers).status_code == 403
    assert client.post(f"/api/owner/complaints/{c['id']}/translate", headers=owner_b).status_code == 404


@pytest.mark.anyio
async def test_gemini_translator_retries_once_on_malformed_json() -> None:
    """First malformed JSON triggers exactly one retry and succeeds on valid JSON."""
    provider = GeminiComplaintTranslatorProvider(
        api_key="test-key-never-logged",
        model="gemini-3.5-flash-lite",
        timeout_seconds=10.0,
    )
    bad = httpx.Response(
        status_code=200,
        json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": "not json"}]}]},
    )
    good = httpx.Response(
        status_code=200,
        json={
            "steps": [
                {
                    "type": "model_output",
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                {
                                    "translated_title": "Bathroom drain blocked",
                                    "translated_description": "A-101 bathroom drain is blocked.",
                                }
                            ),
                        }
                    ],
                }
            ]
        },
    )
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, side_effect=[bad, good]) as mock_post:
        result = await provider.translate_complaint(
            title="குளியலறை வடிகால் அடைப்பு",
            description="A-101 வடிகால் அடைத்துள்ளது.",
            source_language="ta",
            target_language="en",
        )
        assert mock_post.call_count == 2
        assert result.translated_title == "Bathroom drain blocked"
        assert result.target_language == "en"


def test_stale_tamil_translation_refreshed_for_english_owner_on_view(
    client: TestClient,
    db_session: Session,
) -> None:
    """When an English owner views a complaint with a stale Tamil translation, refresh it to English."""
    owner_headers = _register_owner(client, "tx.stale@propmind.com", "en")
    c, tenant_headers = _setup_tenant_and_complaint(
        client,
        owner_headers,
        tenant_email="tx.stale.t@propmind.com",
        tenant_language="te",
        title="బాత్రూమ్ డ్రైన్ జామ్",
        description="A-101 లో బాత్రూమ్ డ్రైన్ మూసుకుపోయింది.",
    )
    row = db_session.execute(select(Complaint).where(Complaint.id == uuid.UUID(c["id"]))).scalar_one()
    row.owner_language_code = "ta"
    row.owner_language_title = "குளியலறை வடிகால் அடைப்பு"
    row.owner_language_description = "A-101 வடிகால் அடைத்துள்ளது."
    row.translation_status = ComplaintTranslationStatus.DONE
    db_session.commit()

    fake = _RecordingFakeTranslator(
        ComplaintTranslationResult(
            translated_title="Bathroom drain blocked",
            translated_description="Bathroom drain is blocked in A-101.",
            target_language="en",
        )
    )
    app.dependency_overrides[get_complaint_translator_provider] = lambda: fake
    try:
        detail = client.get(f"/api/owner/complaints/{c['id']}", headers=owner_headers)
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["owner_language_code"] == "en"
        assert body["owner_language_title"] == "Bathroom drain blocked"
        assert body["owner_language_description"] == "Bathroom drain is blocked in A-101."
        assert body["translation_status"] == "DONE"
        # Original Telugu complaint remains untouched for tenant
        tenant_view = client.get(f"/api/complaints/{c['id']}", headers=tenant_headers).json()
        assert tenant_view["title"] == "బాత్రూమ్ డ్రైన్ జామ్"
        assert len(fake.calls) == 1
        assert fake.calls[0]["target_language"] == "en"
    finally:
        app.dependency_overrides.pop(get_complaint_translator_provider, None)
