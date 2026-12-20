"""Phase 3 & 4 QA Suite: 30 deterministic recurring-issue detection & multilingual scenarios."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.main import app
from app.models.complaint import (
    Complaint,
    ComplaintCategory,
    ComplaintNormalizationStatus,
)
from app.models.infrastructure import InfrastructureGroupType
from app.models.issue_cluster import RecurringIssueCluster
from app.routers.insights import get_complaint_normalizer_provider
from app.services.complaint_normalizer import (
    DisabledComplaintNormalizerProvider,
    NormalizedComplaintResult,
)


class _DictNormalizer:
    def __init__(self, mapping: dict[str, NormalizedComplaintResult]) -> None:
        self._mapping = mapping

    async def normalize_complaint(
        self,
        *,
        title: str,
        description: str,
        category: ComplaintCategory,
        language_hint: str | None,
    ) -> NormalizedComplaintResult:
        if title in self._mapping:
            return self._mapping[title]
        return NormalizedComplaintResult(
            original_language=language_hint or "en",
            normalized_title=title,
            normalized_description=description,
            area="unknown",
            component="unknown",
            issue_type="other",
            symptoms=(),
        )


def _owner(client: TestClient, email: str) -> dict[str, str]:
    client.post(
        "/api/auth/register",
        json={
            "full_name": "QA Scenario Owner",
            "email": email,
            "phone_number": "+91-9800500001",
            "password": "StrongPassword123",
            "role": "OWNER",
            "preferred_language": "en",
        },
    )
    tok = client.post(
        "/api/auth/login", json={"email": email, "password": "StrongPassword123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def _prop_units(
    client: TestClient,
    owner: dict[str, str],
    name: str,
    specs: list[tuple[str, int]],
) -> tuple[dict[str, object], dict[str, object], list[dict[str, object]]]:
    prop = client.post(
        "/api/properties",
        json={
            "property_name": name,
            "property_type": "RESIDENTIAL_COMPLEX",
            "address": "1 QA Rd",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "postal_code": "600001",
            "total_floors": 6,
        },
        headers=owner,
    ).json()
    block = client.post(
        f"/api/properties/{prop['id']}/blocks",
        json={"block_name": "Tower A", "total_floors": 6},
        headers=owner,
    ).json()
    units = [
        client.post(
            f"/api/properties/{prop['id']}/units",
            json={
                "block_id": block["id"],
                "unit_number": num,
                "floor_number": flr,
                "bedrooms": 2,
                "bathrooms": 2,
                "area_sqft": 1100,
            },
            headers=owner,
        ).json()
        for num, flr in specs
    ]
    return prop, block, units


def _tenant_for(
    client: TestClient,
    owner: dict[str, str],
    unit_id: str,
    email: str,
    lang: str = "en",
) -> dict[str, str]:
    client.post(
        "/api/tenants",
        json={
            "full_name": email,
            "email": email,
            "preferred_language": lang,
            "unit_id": unit_id,
            "temporary_password": "TenantPassword123",
        },
        headers=owner,
    )
    tok = client.post(
        "/api/auth/login", json={"email": email, "password": "TenantPassword123"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


# (scenario_id, expect_cluster, link_stack, items: list[(unit_idx, lang, cat, title, area, comp, issue_type, symptoms, days_ago)])
SCENARIOS: list[tuple[str, bool, bool, list[tuple[int, str, str, str, str, str, str, tuple[str, ...], int]]]] = [
    # --- POSITIVE CASES (15) ---
    ("S01_kitchen_pipe_leak_2_flats", True, False, [
        (0, "en", "PLUMBING", "S01 pipe 1", "kitchen", "pipe", "pipe_leak", ("pipe_leak",), 1),
        (1, "en", "PLUMBING", "S01 pipe 2", "kitchen", "pipe", "pipe_leak", ("pipe_leak",), 2),
    ]),
    ("S02_kitchen_sink_and_pipe_shared_symptom", True, False, [
        (0, "en", "PLUMBING", "S02 sink 1", "kitchen", "sink", "sink_leak", ("pipe_leak",), 1),
        (1, "en", "PLUMBING", "S02 pipe 2", "kitchen", "pipe", "pipe_leak", ("pipe_leak",), 2),
    ]),
    ("S03_drain_block_3_floors_with_stack", True, True, [
        (0, "en", "DRAINAGE", "S03 d1", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 1),
        (1, "en", "DRAINAGE", "S03 d2", "bathroom", "drain", "slow_drainage", ("slow_drainage",), 2),
        (2, "en", "DRAINAGE", "S03 d3", "bathroom", "drain", "sewage_backflow", ("sewage_backflow",), 3),
    ]),
    ("S04_tamil_and_english_drainage", True, False, [
        (0, "ta", "DRAINAGE", "S04 ta", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 1),
        (1, "en", "DRAINAGE", "S04 en", "bathroom", "drain", "slow_drainage", ("slow_drainage",), 2),
    ]),
    ("S05_telugu_and_hindi_drainage", True, False, [
        (0, "te", "DRAINAGE", "S05 te", "bathroom", "drain", "slow_drainage", ("slow_drainage",), 1),
        (1, "hi", "DRAINAGE", "S05 hi", "bathroom", "drain", "foul_odor", ("foul_odor",), 2),
    ]),
    ("S06_malayalam_and_english_pipe_leak", True, False, [
        (0, "ml", "PLUMBING", "S06 ml", "kitchen", "pipe", "pipe_leak", ("pipe_leak",), 1),
        (1, "en", "PLUMBING", "S06 en", "kitchen", "pipe", "pipe_leak", ("pipe_leak",), 2),
    ]),
    ("S07_plumbing_and_drainage_compatible_flow", True, False, [
        (0, "en", "PLUMBING", "S07 p1", "bathroom", "floor_drain", "sewage_backflow", ("sewage_backflow",), 1),
        (1, "en", "DRAINAGE", "S07 d2", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S08_low_water_pressure_3_flats", True, True, [
        (0, "en", "PLUMBING", "S08 w1", "bathroom", "tap", "low_pressure", ("low_pressure",), 1),
        (1, "en", "PLUMBING", "S08 w2", "bathroom", "shower", "low_pressure", ("low_pressure",), 2),
        (2, "en", "PLUMBING", "S08 w3", "bathroom", "tap", "low_pressure", ("low_pressure",), 3),
    ]),
    ("S09_ceiling_seepage_2_flats", True, False, [
        (0, "en", "PLUMBING", "S09 s1", "bathroom", "ceiling", "seepage", ("seepage",), 1),
        (1, "en", "STRUCTURAL", "S09 s2", "bathroom", "ceiling", "seepage", ("seepage",), 2),
    ]),
    ("S10_power_trip_2_flats", True, False, [
        (0, "en", "ELECTRICAL", "S10 e1", "corridor", "switchboard", "power_trip", ("power_trip",), 1),
        (1, "en", "ELECTRICAL", "S10 e2", "corridor", "switchboard", "power_trip", ("power_trip",), 3),
    ]),
    ("S11_lift_vibration_2_flats", True, False, [
        (0, "en", "LIFT", "S11 l1", "lift", "lift_motor", "lift_vibration", ("lift_vibration",), 1),
        (1, "en", "LIFT", "S11 l2", "lift", "lift_door", "lift_stuck", ("lift_stuck",), 2),
    ]),
    ("S12_corridor_cleaning_2_flats", True, False, [
        (0, "en", "CLEANING", "S12 c1", "corridor", "unknown", "cleaning_issue", ("cleaning_issue",), 1),
        (1, "en", "CLEANING", "S12 c2", "corridor", "unknown", "cleaning_issue", ("cleaning_issue",), 4),
    ]),
    ("S13_parking_security_2_flats", True, False, [
        (0, "en", "SECURITY", "S13 g1", "exterior", "unknown", "security_issue", ("security_issue",), 1),
        (1, "en", "SECURITY", "S13 g2", "exterior", "unknown", "security_issue", ("security_issue",), 5),
    ]),
    ("S14_balcony_drain_2_flats", True, False, [
        (0, "en", "DRAINAGE", "S14 b1", "balcony", "drain", "drain_blockage", ("drain_blockage",), 1),
        (1, "en", "DRAINAGE", "S14 b2", "balcony", "drain", "slow_drainage", ("slow_drainage",), 2),
    ]),
    ("S15_wall_crack_2_flats", True, False, [
        (0, "en", "STRUCTURAL", "S15 w1", "living_room", "wall", "structural_crack", ("structural_crack",), 1),
        (1, "en", "STRUCTURAL", "S15 w2", "living_room", "wall", "structural_crack", ("structural_crack",), 2),
    ]),
    # --- NEGATIVE / EDGE CASES (15) ---
    ("S16_same_unit_repeated_twice", False, False, [
        (0, "en", "DRAINAGE", "S16 d1", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 1),
        (0, "en", "DRAINAGE", "S16 d2", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S17_kitchen_tap_vs_bathroom_drain", False, False, [
        (0, "en", "PLUMBING", "S17 tap", "kitchen", "tap", "tap_leak", ("tap_leak",), 1),
        (1, "en", "DRAINAGE", "S17 drain", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S18_kitchen_tap_vs_kitchen_drain_block", False, False, [
        (0, "en", "PLUMBING", "S18 tap", "kitchen", "tap", "tap_leak", ("tap_leak",), 1),
        (1, "en", "DRAINAGE", "S18 drain", "kitchen", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S19_electrical_vs_plumbing_same_area", False, False, [
        (0, "en", "ELECTRICAL", "S19 elec", "bathroom", "switchboard", "power_trip", ("power_trip",), 1),
        (1, "en", "PLUMBING", "S19 plumb", "bathroom", "pipe", "pipe_leak", ("pipe_leak",), 2),
    ]),
    ("S20_bathroom_vs_balcony_drain", False, False, [
        (0, "en", "DRAINAGE", "S20 bath", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 1),
        (1, "en", "DRAINAGE", "S20 balc", "balcony", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S21_generic_water_keyword_only", False, False, [
        (0, "en", "OTHER", "S21 g1", "unknown", "unknown", "other", (), 1),
        (1, "en", "OTHER", "S21 g2", "unknown", "unknown", "other", (), 2),
    ]),
    ("S22_outside_30_day_window", False, False, [
        (0, "en", "DRAINAGE", "S22 old1", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 45),
        (1, "en", "DRAINAGE", "S22 new2", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 1),
    ]),
    ("S23_both_outside_window", False, False, [
        (0, "en", "DRAINAGE", "S23 old1", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 60),
        (1, "en", "DRAINAGE", "S23 old2", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 50),
    ]),
    ("S24_single_complaint_only", False, False, [
        (0, "en", "DRAINAGE", "S24 solo", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 1),
    ]),
    ("S25_incompatible_category_electrical_drain", False, False, [
        (0, "en", "ELECTRICAL", "S25 e1", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 1),
        (1, "en", "DRAINAGE", "S25 d2", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S26_wiring_spark_vs_light_out", False, False, [
        (0, "en", "ELECTRICAL", "S26 spark", "bedroom", "wiring", "wiring_spark", ("wiring_spark",), 1),
        (1, "en", "ELECTRICAL", "S26 light", "bedroom", "light", "light_out", ("light_out",), 2),
    ]),
    ("S27_pipe_leak_vs_low_pressure", False, False, [
        (0, "en", "PLUMBING", "S27 leak", "bathroom", "pipe", "pipe_leak", ("pipe_leak",), 1),
        (1, "en", "PLUMBING", "S27 pres", "bathroom", "tap", "low_pressure", ("low_pressure",), 2),
    ]),
    ("S28_seepage_vs_drain_blockage", False, False, [
        (0, "en", "PLUMBING", "S28 seep", "bathroom", "wall", "seepage", ("seepage",), 1),
        (1, "en", "DRAINAGE", "S28 drain", "bathroom", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S29_area_unknown_same_issue", False, False, [
        (0, "en", "DRAINAGE", "S29 u1", "unknown", "drain", "drain_blockage", ("drain_blockage",), 1),
        (1, "en", "DRAINAGE", "S29 u2", "unknown", "drain", "drain_blockage", ("drain_blockage",), 2),
    ]),
    ("S30_cleaning_vs_security_corridor", False, False, [
        (0, "en", "CLEANING", "S30 c1", "corridor", "unknown", "cleaning_issue", ("cleaning_issue",), 1),
        (1, "en", "SECURITY", "S30 s2", "corridor", "unknown", "security_issue", ("security_issue",), 2),
    ]),
]


@pytest.mark.parametrize(("scenario_id", "expect_cluster", "link_stack", "items"), SCENARIOS)
def test_qa_detection_scenario_matrix(
    client: TestClient,
    db_session: Session,
    scenario_id: str,
    expect_cluster: bool,
    link_stack: bool,
    items: list[tuple[int, str, str, str, str, str, str, tuple[str, ...], int]],
) -> None:
    """Execute 30 deterministic positive & negative detection scenarios."""
    owner = _owner(client, f"qa.{scenario_id}@propmind.com")
    prop, block, units = _prop_units(
        client, owner, f"Prop {scenario_id}", [("U-101", 1), ("U-201", 2), ("U-301", 3)]
    )
    if link_stack:
        g = client.post(
            f"/api/owner/properties/{prop['id']}/infrastructure",
            json={"name": f"Stack {scenario_id}", "group_type": InfrastructureGroupType.DRAINAGE_STACK.value, "block_id": block["id"]},
            headers=owner,
        ).json()
        client.put(
            f"/api/owner/properties/{prop['id']}/infrastructure/{g['id']}/units",
            json={"unit_ids": [u["id"] for u in units]},
            headers=owner,
        )

    tenants: dict[int, dict[str, str]] = {}
    mapping: dict[str, NormalizedComplaintResult] = {}
    now = datetime.now(UTC)

    for idx, lang, cat, title, area, comp, issue_type, symptoms, days_ago in items:
        if idx not in tenants:
            tenants[idx] = _tenant_for(client, owner, units[idx]["id"], f"qa.{scenario_id}.{idx}@propmind.com", lang)
        res = client.post(
            "/api/complaints",
            json={"title": title, "description": f"Scenario {scenario_id} body", "category": cat, "preferred_language": lang},
            headers=tenants[idx],
        ).json()
        row = db_session.execute(select(Complaint).where(Complaint.id == uuid.UUID(res["id"]))).scalar_one()
        row.created_at = now - timedelta(days=days_ago)
        row.normalization_status = ComplaintNormalizationStatus.PENDING
        db_session.commit()
        mapping[title] = NormalizedComplaintResult(
            original_language=lang,
            normalized_title=title,
            normalized_description=f"Normalized {title}",
            area=area,
            component=comp,
            issue_type=issue_type,
            symptoms=symptoms,
        )

    app.dependency_overrides[get_complaint_normalizer_provider] = lambda: _DictNormalizer(mapping)
    try:
        det = client.post(
            "/api/owner/insights/detect",
            json={"property_id": prop["id"], "window_days": 30},
            headers=owner,
        )
        assert det.status_code == 200, det.text
        created = det.json()["clusters_created"]
        if expect_cluster:
            assert created == 1, f"{scenario_id}: expected 1 cluster, got {created}"
            cid = det.json()["cluster_ids"][0]
            cluster = db_session.execute(
                select(RecurringIssueCluster).where(RecurringIssueCluster.id == uuid.UUID(cid))
            ).scalar_one()
            # Topology must ONLY be verified when explicit stack links exist
            assert (cluster.infrastructure_group_id is not None) == link_stack
            # Idempotency check
            det2 = client.post(
                "/api/owner/insights/detect",
                json={"property_id": prop["id"], "window_days": 30},
                headers=owner,
            ).json()
            assert det2["clusters_created"] == 0
        else:
            assert created == 0, f"{scenario_id}: FALSE POSITIVE — unexpected cluster created"
    finally:
        app.dependency_overrides.pop(get_complaint_normalizer_provider, None)


def test_qa_cross_property_never_clusters(client: TestClient) -> None:
    """S31: Identical complaints in different properties owned by same owner MUST NOT cluster."""
    owner = _owner(client, "qa.s31@propmind.com")
    p1, _, u1 = _prop_units(client, owner, "Prop 1", [("A-101", 1)])
    p2, _, u2 = _prop_units(client, owner, "Prop 2", [("A-101", 1)])
    t1 = _tenant_for(client, owner, u1[0]["id"], "qa.s31.t1@propmind.com")
    t2 = _tenant_for(client, owner, u2[0]["id"], "qa.s31.t2@propmind.com")
    client.post("/api/complaints", json={"title": "Bathroom drain blocked", "description": "Bathroom drain blocked.", "category": "DRAINAGE"}, headers=t1)
    client.post("/api/complaints", json={"title": "Bathroom drain blocked", "description": "Bathroom drain blocked.", "category": "DRAINAGE"}, headers=t2)
    app.dependency_overrides[get_complaint_normalizer_provider] = lambda: DisabledComplaintNormalizerProvider()
    try:
        assert client.post("/api/owner/insights/detect", json={"property_id": p1["id"]}, headers=owner).json()["clusters_created"] == 0
        assert client.post("/api/owner/insights/detect", json={"property_id": p2["id"]}, headers=owner).json()["clusters_created"] == 0
    finally:
        app.dependency_overrides.pop(get_complaint_normalizer_provider, None)
