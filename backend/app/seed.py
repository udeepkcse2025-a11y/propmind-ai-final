"""Re-runnable demo seed script for PropMind AI.

Usage (from backend/):
    python -m app.seed

Deletes ONLY previous demo data belonging to `demo.owner@propmind.com` (and the
demo tenant accounts created by this script) before recreating valid rows using
the real Argon2id password helper and all PostgreSQL constraints.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.complaint import (
    Complaint,
    ComplaintCategory,
    ComplaintNormalizationStatus,
    ComplaintPriority,
    ComplaintStatus,
    ComplaintTranslationStatus,
)
from app.models.infrastructure import (
    InfrastructureGroup,
    InfrastructureGroupType,
    UnitInfrastructureLink,
)
from app.models.issue_cluster import (
    ClusterVerificationStatus,
    RecurringIssueCluster,
    RecurringIssueClusterComplaint,
)
from app.models.property import ApartmentUnit, BuildingBlock, Property, PropertyType
from app.models.tenant import TenantAssignment
from app.models.user import User, UserRole
from app.security import hash_password
from app.services.complaint_normalizer import DisabledComplaintNormalizerProvider
from app.services.issue_detection import run_recurring_issue_detection

DEMO_OWNER_EMAIL = "demo.owner@propmind.com"
DEMO_OWNER_PASSWORD = "DemoOwner123"
DEMO_TENANT_PASSWORD = "DemoTenant123"
DEMO_PROPERTY_NAME = "Green Residency"

# (unit_number, full_name, email, phone, preferred_language)
_TENANT_SPECS: list[tuple[str, str, str, str, str]] = [
    # Tower A — 10 active tenants (including tenant.a401 with NO complaints for live demo)
    ("A-101", "Lakshmi Narayanan", "tenant.a101@propmind.com", "+919000100101", "te"),
    ("A-102", "Arjun Nair", "tenant.a102@propmind.com", "+919000100102", "ml"),
    ("A-103", "Priya Subramanian", "tenant.a103@propmind.com", "+919000100103", "ta"),
    ("A-201", "Rohit Sharma", "tenant.a201@propmind.com", "+919000100201", "hi"),
    ("A-202", "Meera Krishnan", "tenant.a202@propmind.com", "+919000100202", "en"),
    ("A-301", "Karthik Raman", "tenant.a301@propmind.com", "+919000100301", "en"),
    ("A-302", "Ananya Reddy", "tenant.a302@propmind.com", "+919000100302", "te"),
    ("A-303", "Deepak Verma", "tenant.a303@propmind.com", "+919000100303", "hi"),
    ("A-401", "Kavya Rao", "tenant.a401@propmind.com", "+919000100401", "te"),
    ("A-402", "Suresh Menon", "tenant.a402@propmind.com", "+919000100402", "ml"),
    # Tower B — 4 active tenants
    ("B-101", "Divya Iyer", "tenant.b101@propmind.com", "+919000200101", "ta"),
    ("B-203", "Vikram Patel", "tenant.b203@propmind.com", "+919000200203", "en"),
    ("B-302", "Neha Gupta", "tenant.b302@propmind.com", "+919000200302", "hi"),
    ("B-404", "Sanjay Kumar", "tenant.b404@propmind.com", "+919000200404", "te"),
]


def _cleanup_existing_demo_data(db: Session) -> None:
    """Delete ONLY previous demo owner, demo tenants, and all records they own."""
    demo_tenant_emails = [spec[2] for spec in _TENANT_SPECS]
    demo_owner = db.execute(
        select(User).where(User.email == DEMO_OWNER_EMAIL)
    ).scalar_one_or_none()
    if demo_owner is not None:
        # Cascades to properties -> blocks, units, assignments, complaints, groups, clusters
        db.delete(demo_owner)
        db.flush()

    db.execute(
        delete(User).where(
            User.email.in_(demo_tenant_emails),
            User.role == UserRole.TENANT,
        )
    )
    db.flush()


def seed_demo_data(db: Session) -> dict[str, object]:
    """Seed Green Residency demo data idempotently and run detection once."""
    _cleanup_existing_demo_data(db)
    now = datetime.now(UTC)

    # 1. Demo owner (English preferred language)
    owner = User(
        full_name="Rajeshwaran Sundaram",
        email=DEMO_OWNER_EMAIL,
        phone_number="+919000000001",
        hashed_password=hash_password(DEMO_OWNER_PASSWORD),
        role=UserRole.OWNER,
        preferred_language="en",
        is_active=True,
    )
    db.add(owner)
    db.flush()

    # 2. Property: Green Residency, Chennai
    prop = Property(
        owner_id=owner.id,
        property_name=DEMO_PROPERTY_NAME,
        property_type=PropertyType.RESIDENTIAL_COMPLEX,
        address="42 Anna Salai, Guindy",
        city="Chennai",
        state="Tamil Nadu",
        postal_code="600032",
        total_floors=4,
        description="Illustrative demo complex with Tower A and Tower B.",
    )
    db.add(prop)
    db.flush()

    # 3. Blocks & units (4 floors x 4 flats per floor per tower = 32 units)
    blocks: dict[str, BuildingBlock] = {}
    units_by_num: dict[str, ApartmentUnit] = {}
    for block_name, prefix in (("Tower A", "A"), ("Tower B", "B")):
        block = BuildingBlock(
            property_id=prop.id,
            block_name=block_name,
            total_floors=4,
        )
        db.add(block)
        db.flush()
        blocks[block_name] = block

        for floor in range(1, 5):
            for flat_idx in range(1, 5):
                unit_num = f"{prefix}-{floor}0{flat_idx}"
                unit = ApartmentUnit(
                    property_id=prop.id,
                    block_id=block.id,
                    unit_number=unit_num,
                    floor_number=floor,
                    bedrooms=2 if flat_idx % 2 == 1 else 3,
                    bathrooms=Decimal("2.0"),
                    area_sqft=Decimal("1150.00") if flat_idx % 2 == 1 else Decimal("1450.00"),
                )
                db.add(unit)
                db.flush()
                units_by_num[unit_num] = unit

    # 4. Infrastructure topology (explicit drainage stacks in Tower A)
    stack_1 = InfrastructureGroup(
        property_id=prop.id,
        block_id=blocks["Tower A"].id,
        name="Tower A Drainage Stack 1",
        group_type=InfrastructureGroupType.DRAINAGE_STACK,
        notes="Shared vertical bathroom drainage line for 01-series flats in Tower A.",
    )
    stack_2 = InfrastructureGroup(
        property_id=prop.id,
        block_id=blocks["Tower A"].id,
        name="Tower A Drainage Stack 2",
        group_type=InfrastructureGroupType.DRAINAGE_STACK,
        notes="Shared vertical bathroom drainage line for 02-series flats in Tower A.",
    )
    db.add_all([stack_1, stack_2])
    db.flush()

    for unit_num in ("A-101", "A-201", "A-301", "A-401"):
        db.add(
            UnitInfrastructureLink(
                property_id=prop.id,
                unit_id=units_by_num[unit_num].id,
                group_id=stack_1.id,
            )
        )
    for unit_num in ("A-102", "A-202", "A-302", "A-402"):
        db.add(
            UnitInfrastructureLink(
                property_id=prop.id,
                unit_id=units_by_num[unit_num].id,
                group_id=stack_2.id,
            )
        )
    db.flush()

    # 5. Tenants & active assignments (10 Tower A + 4 Tower B)
    tenant_hashed_pw = hash_password(DEMO_TENANT_PASSWORD)
    tenants_by_unit: dict[str, User] = {}
    for unit_num, full_name, email, phone, lang in _TENANT_SPECS:
        user = User(
            full_name=full_name,
            email=email,
            phone_number=phone,
            hashed_password=tenant_hashed_pw,
            role=UserRole.TENANT,
            preferred_language=lang,
            is_active=True,
        )
        db.add(user)
        db.flush()
        tenants_by_unit[unit_num] = user
        db.add(
            TenantAssignment(
                tenant_user_id=user.id,
                property_id=prop.id,
                unit_id=units_by_num[unit_num].id,
                onboarded_by_owner_id=owner.id,
                move_in_date=(now - timedelta(days=180)).date(),
                is_active=True,
            )
        )
    db.flush()

    def _add_complaint(
        *,
        unit_num: str,
        title: str,
        description: str,
        category: ComplaintCategory,
        status: ComplaintStatus,
        priority: ComplaintPriority,
        lang: str,
        days_ago: float,
        norm_title: str,
        norm_desc: str,
        norm_symptoms: dict[str, object],
        ta_title: str,
        ta_desc: str,
    ) -> Complaint:
        ts = now - timedelta(days=days_ago)
        complaint = Complaint(
            tenant_user_id=tenants_by_unit[unit_num].id,
            property_id=prop.id,
            unit_id=units_by_num[unit_num].id,
            title=title,
            description=description,
            category=category,
            priority=priority,
            status=status,
            preferred_language=lang,
            original_language=lang,
            normalized_title=norm_title,
            normalized_description=norm_desc,
            normalized_symptoms=norm_symptoms,
            normalization_status=ComplaintNormalizationStatus.NORMALIZED,
            owner_language_title=norm_title if lang != "en" else None,
            owner_language_description=norm_desc if lang != "en" else None,
            owner_language_code="en",
            translation_status=(
                ComplaintTranslationStatus.DONE
                if lang != "en"
                else ComplaintTranslationStatus.SKIPPED
            ),
            is_demo_data=True,
            created_at=ts,
            updated_at=ts,
        )
        db.add(complaint)
        db.flush()
        return complaint

    # 6a. Three active OPEN bathroom drainage complaints on Tower A Drainage Stack 1
    # (A-401 intentionally left WITHOUT a complaint for live demo submission)
    c_a101 = _add_complaint(
        unit_num="A-101",
        title="బాత్రూమ్ డ్రైన్ జామ్ అయింది",
        description="A-101 బాత్రూమ్ ఫ్లోర్ డ్రైన్ నుండి నీరు చాలా నెమ్మదిగా వెళ్తోంది మరియు చెడు వాసన వస్తోంది.",
        category=ComplaintCategory.DRAINAGE,
        status=ComplaintStatus.OPEN,
        priority=ComplaintPriority.HIGH,
        lang="te",
        days_ago=3.0,
        norm_title="Bathroom drain blocked",
        norm_desc="Water is draining very slowly from the bathroom floor drain in A-101 with foul odor.",
        norm_symptoms={
            "area": "bathroom",
            "component": "floor_drain",
            "issue_type": "drain_blockage",
            "symptoms": ["drain_blockage", "slow_drainage", "foul_odor"],
        },
        ta_title="குளியலறை வடிகால் அடைப்பு (A-101)",
        ta_desc="A-101 குளியலறை வடிகாலில் தண்ணீர் மிகவும் மெதுவாக செல்கிறது மற்றும் துர்நாற்றம் வீசுகிறது.",
    )
    c_a201 = _add_complaint(
        unit_num="A-201",
        title="बाथरूम की नाली में पानी जमा है",
        description="A-201 के बाथरूम की नाली से पानी धीरे-धीरे निकल रहा है और नीचे से बदबू आ रही है।",
        category=ComplaintCategory.DRAINAGE,
        status=ComplaintStatus.OPEN,
        priority=ComplaintPriority.HIGH,
        lang="hi",
        days_ago=2.0,
        norm_title="Water standing in bathroom drain",
        norm_desc="Water drains slowly from the bathroom drain in A-201 with foul odor.",
        norm_symptoms={
            "area": "bathroom",
            "component": "drain",
            "issue_type": "slow_drainage",
            "symptoms": ["slow_drainage", "foul_odor"],
        },
        ta_title="குளியலறை வடிகாலில் தண்ணீர் தேக்கம் (A-201)",
        ta_desc="A-201 குளியலறை வடிகாலில் தண்ணீர் மெதுவாக செல்கிறது மற்றும் துர்நாற்றம் வீசுகிறது.",
    )
    c_a301 = _add_complaint(
        unit_num="A-301",
        title="Bathroom drain slow draining",
        description="Water is standing near the A-301 bathroom drain after every shower and drains very slowly.",
        category=ComplaintCategory.DRAINAGE,
        status=ComplaintStatus.OPEN,
        priority=ComplaintPriority.MEDIUM,
        lang="en",
        days_ago=0.8,
        norm_title="Bathroom drain slow draining",
        norm_desc="Water is standing near the A-301 bathroom drain and drains very slowly.",
        norm_symptoms={
            "area": "bathroom",
            "component": "drain",
            "issue_type": "slow_drainage",
            "symptoms": ["slow_drainage"],
        },
        ta_title="குளியலறை வடிகால் மெதுவாக செல்கிறது (A-301)",
        ta_desc="A-301 குளியலறையில் குளித்த பிறகு தண்ணீர் தேங்கி மிகவும் மெதுவாக வடிகிறது.",
    )

    # 6b. Negative case 1: OPEN electrical complaint in A-102
    c_neg_elec = _add_complaint(
        unit_num="A-102",
        title="MCB ഇടയ്ക്കിടെ ട്രിപ്പാകുന്നു",
        description="A-102 ലെ സ്വിച്ച്ബോർഡിലെ MCB വാട്ടർ ഹീറ്റർ ഓൺ ചെയ്യുമ്പോൾ ട്രിപ്പാകുന്നു.",
        category=ComplaintCategory.ELECTRICAL,
        status=ComplaintStatus.OPEN,
        priority=ComplaintPriority.MEDIUM,
        lang="ml",
        days_ago=1.5,
        norm_title="MCB tripping frequently",
        norm_desc="The MCB in the A-102 switchboard trips when turning on the water heater.",
        norm_symptoms={
            "area": "bathroom",
            "component": "switchboard",
            "issue_type": "power_trip",
            "symptoms": ["power_trip"],
        },
        ta_title="MCB அடிக்கடி டிரிப் ஆகிறது (A-102)",
        ta_desc="A-102 இல் வாட்டர் ஹீட்டர் இயக்கும்போது சுவிட்ச்போர்டு MCB டிரிப் ஆகிறது.",
    )

    # 6c. Negative case 2: OPEN balcony drainage complaint in Tower B (B-203, different stack)
    c_neg_tower_b = _add_complaint(
        unit_num="B-203",
        title="Balcony rain drain clogged",
        description="Leaves are blocking the balcony rainwater drain outlet in B-203.",
        category=ComplaintCategory.DRAINAGE,
        status=ComplaintStatus.OPEN,
        priority=ComplaintPriority.LOW,
        lang="en",
        days_ago=1.0,
        norm_title="Balcony drain clogged",
        norm_desc="Leaves are blocking the balcony rainwater drain outlet in B-203.",
        norm_symptoms={
            "area": "balcony",
            "component": "drain",
            "issue_type": "drain_blockage",
            "symptoms": ["drain_blockage"],
        },
        ta_title="பால்கனி மழைநீர் வடிகால் அடைப்பு (B-203)",
        ta_desc="B-203 பால்கனி மழைநீர் வடிகாலில் இலைகள் அடைத்துள்ளன.",
    )

    # 6d. Six older RESOLVED / CLOSED historical complaints (40 to 90 days ago)
    _add_complaint(
        unit_num="A-103",
        title="சமையலறை குழாய் சொட்டுகிறது",
        description="A-103 சமையலறை குழாயில் இருந்து தண்ணீர் சொட்டுகிறது.",
        category=ComplaintCategory.PLUMBING,
        status=ComplaintStatus.RESOLVED,
        priority=ComplaintPriority.LOW,
        lang="ta",
        days_ago=45.0,
        norm_title="Kitchen tap dripping",
        norm_desc="Water is dripping from the kitchen tap in A-103.",
        norm_symptoms={"area": "kitchen", "component": "tap", "issue_type": "tap_leak", "symptoms": ["tap_leak"]},
        ta_title="சமையலறை குழாய் சொட்டுகிறது",
        ta_desc="A-103 சமையலறை குழாயில் இருந்து தண்ணீர் சொட்டுகிறது.",
    )
    _add_complaint(
        unit_num="A-202",
        title="Corridor light flickering",
        description="Hallway LED light outside A-202 is flickering.",
        category=ComplaintCategory.ELECTRICAL,
        status=ComplaintStatus.CLOSED,
        priority=ComplaintPriority.LOW,
        lang="en",
        days_ago=52.0,
        norm_title="Corridor light flickering",
        norm_desc="Hallway LED light outside A-202 is flickering.",
        norm_symptoms={"area": "corridor", "component": "light", "issue_type": "light_out", "symptoms": ["light_out"]},
        ta_title="நடைபாதை விளக்கு மினுக்கிறது (A-202)",
        ta_desc="A-202 வெளியே உள்ள நடைபாதை LED விளக்கு மினுக்கிறது.",
    )
    _add_complaint(
        unit_num="A-302",
        title="లిఫ్ట్ తలుపు సరిగ్గా మూసుకోవడం లేదు",
        description="A-302 ఫ్లోర్‌లో లిఫ్ట్ తలుపు నెమ్మదిగా మూసుకుంటోంది.",
        category=ComplaintCategory.LIFT,
        status=ComplaintStatus.RESOLVED,
        priority=ComplaintPriority.MEDIUM,
        lang="te",
        days_ago=61.0,
        norm_title="Lift door closing slowly",
        norm_desc="The lift door on floor 3 closes slowly.",
        norm_symptoms={"area": "lift", "component": "lift_door", "issue_type": "lift_stuck", "symptoms": ["lift_stuck"]},
        ta_title="லிஃப்ட் கதவு மெதுவாக மூடுகிறது",
        ta_desc="மூன்றாவது தளத்தில் லிஃப்ட் கதவு மெதுவாக மூடுகிறது.",
    )
    _add_complaint(
        unit_num="A-303",
        title="सीढ़ियों की सफाई ठीक नहीं हुई",
        description="तीसरी मंजिल की सीढ़ियों पर धूल जमा है।",
        category=ComplaintCategory.CLEANING,
        status=ComplaintStatus.CLOSED,
        priority=ComplaintPriority.LOW,
        lang="hi",
        days_ago=70.0,
        norm_title="Staircase cleaning needed",
        norm_desc="Dust has accumulated on the third floor staircase.",
        norm_symptoms={"area": "corridor", "component": "unknown", "issue_type": "cleaning_issue", "symptoms": ["cleaning_issue"]},
        ta_title="படிக்கட்டு சுத்தம் செய்ய வேண்டும்",
        ta_desc="மூன்றாவது தள படிக்கட்டில் தூசி சேர்ந்துள்ளது.",
    )
    _add_complaint(
        unit_num="B-101",
        title="பார்க்கிங் கேட் பூட்டு தளர்வு",
        description="Tower B பக்கவாட்டு கேட் பூட்டு சரியாக பூட்டவில்லை.",
        category=ComplaintCategory.SECURITY,
        status=ComplaintStatus.CLOSED,
        priority=ComplaintPriority.MEDIUM,
        lang="ta",
        days_ago=78.0,
        norm_title="Parking gate latch loose",
        norm_desc="The side gate latch in Tower B does not close properly.",
        norm_symptoms={"area": "exterior", "component": "unknown", "issue_type": "security_issue", "symptoms": ["security_issue"]},
        ta_title="பார்க்கிங் கேட் பூட்டு தளர்வு",
        ta_desc="Tower B பக்கவாட்டு கேட் பூட்டு சரியாக பூட்டவில்லை.",
    )
    _add_complaint(
        unit_num="B-302",
        title="दीवार में हल्की दरार",
        description="B-302 के लिविंग रूम की दीवार पर हल्की दरार दिख रही है।",
        category=ComplaintCategory.STRUCTURAL,
        status=ComplaintStatus.RESOLVED,
        priority=ComplaintPriority.MEDIUM,
        lang="hi",
        days_ago=88.0,
        norm_title="Minor wall crack",
        norm_desc="A minor hairline crack is visible on the living room wall in B-302.",
        norm_symptoms={"area": "living_room", "component": "wall", "issue_type": "structural_crack", "symptoms": ["structural_crack"]},
        ta_title="சுவரில் சிறிய விரிசல் (B-302)",
        ta_desc="B-302 வரவேற்பறை சுவரில் சிறிய விரிசல் தெரிகிறது.",
    )

    db.commit()

    # 7. Run detection once so the A-101/A-201/A-301 cluster exists immediately
    summary = asyncio.run(
        run_recurring_issue_detection(
            db=db,
            property_id=prop.id,
            normalizer=DisabledComplaintNormalizerProvider(),
            window_days=30,
            now=now,
        )
    )

    clusters = list(
        db.execute(
            select(RecurringIssueCluster).where(
                RecurringIssueCluster.property_id == prop.id
            )
        )
        .scalars()
        .all()
    )
    linked_ids: set[str] = set()
    if clusters:
        linked_ids = {
            str(cid)
            for cid in db.execute(
                select(RecurringIssueClusterComplaint.complaint_id).where(
                    RecurringIssueClusterComplaint.cluster_id == clusters[0].id
                )
            )
            .scalars()
            .all()
        }

    assert len(clusters) == 1, f"Expected 1 cluster, got {len(clusters)}"
    assert clusters[0].verification_status == ClusterVerificationStatus.POSSIBLE_SHARED_ISSUE
    assert {str(c_a101.id), str(c_a201.id), str(c_a301.id)} == linked_ids
    assert str(c_neg_elec.id) not in linked_ids
    assert str(c_neg_tower_b.id) not in linked_ids

    return {
        "property_id": str(prop.id),
        "property_name": prop.property_name,
        "owner_email": DEMO_OWNER_EMAIL,
        "owner_password": DEMO_OWNER_PASSWORD,
        "tenant_password": DEMO_TENANT_PASSWORD,
        "units_total": len(units_by_num),
        "tower_a_units": 16,
        "tower_b_units": 16,
        "tenants_total": len(_TENANT_SPECS),
        "complaints_total": 11,
        "clusters_created": summary.clusters_created,
        "cluster_title": clusters[0].title,
        "cluster_linked_complaints": len(linked_ids),
    }


def main() -> None:
    if SessionLocal is None:
        raise RuntimeError("Database engine is not initialized.")
    with SessionLocal() as db:
        result = seed_demo_data(db)

    print("=== PropMind AI Demo Seed Complete ===")
    print(f"Property: {result['property_name']} ({result['property_id']})")
    print(f"Units: {result['units_total']} (Tower A: {result['tower_a_units']}, Tower B: {result['tower_b_units']})")
    print(f"Active Tenants: {result['tenants_total']} | Complaints: {result['complaints_total']} (all is_demo_data=true)")
    print(f"Clusters created: {result['clusters_created']} — {result['cluster_title']} ({result['cluster_linked_complaints']} linked complaints)")
    print()
    print("Logins:")
    print(f"  Owner  : {result['owner_email']} / {result['owner_password']} (English)")
    print(f"  Tenants: tenant.a101@propmind.com .. tenant.b404@propmind.com / {result['tenant_password']}")
    print()
    print("Live demo step:")
    print("  Log in as tenant.a401@propmind.com (Telugu), submit a bathroom drainage complaint, and watch the Tower A Drainage Stack 1 cluster grow from 3 to 4.")


if __name__ == "__main__":
    main()
