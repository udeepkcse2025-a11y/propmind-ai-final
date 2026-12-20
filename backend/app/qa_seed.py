"""Isolated, reproducible, idempotent QA dataset generator for PropMind AI.

Usage (from backend/):
    python -m app.qa_seed            # Reset ONLY @propmind.qa data & recreate
    python -m app.qa_seed --cleanup  # Remove ONLY @propmind.qa data & qa_* images

Safety guarantees:
- Refuses to run when ENVIRONMENT is 'production'.
- NEVER modifies or deletes real users or `demo.owner@propmind.test`.
- All accounts use synthetic `@propmind.qa` emails and fake `+9198000xxxxx` numbers.
- All complaints set `is_demo_data=True`.
"""

import argparse
import io
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.attachment import ComplaintAttachment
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
from app.models.property import ApartmentUnit, BuildingBlock, Property, PropertyType
from app.models.tenant import TenantAssignment
from app.models.user import User, UserRole
from app.security import hash_password

QA_DOMAIN = "@propmind.qa"
QA_OWNER_EMAILS = ("qa.owner.1@propmind.qa", "qa.owner.2@propmind.qa")
QA_PASSWORD = "QaTestPassword123"
QA_STORAGE_PREFIX = "qa_"

# Deterministic RNG seed so every run produces the exact same dataset
_RNG = random.Random(20261220)

_LANG_TEMPLATES: dict[str, list[tuple[ComplaintCategory, str, str, dict[str, object]]]] = {
    "en": [
        (ComplaintCategory.DRAINAGE, "Bathroom drain blocked", "Water drains very slowly in the bathroom floor drain.", {"area": "bathroom", "component": "drain", "issue_type": "drain_blockage", "symptoms": ["drain_blockage", "slow_drainage"]}),
        (ComplaintCategory.PLUMBING, "Kitchen pipe leaking", "Water is leaking from the pipe under the kitchen sink.", {"area": "kitchen", "component": "pipe", "issue_type": "pipe_leak", "symptoms": ["pipe_leak"]}),
        (ComplaintCategory.PLUMBING, "Kitchen tap dripping", "Steady drip from the kitchen tap faucet.", {"area": "kitchen", "component": "tap", "issue_type": "tap_leak", "symptoms": ["tap_leak"]}),
        (ComplaintCategory.ELECTRICAL, "MCB tripping frequently", "Switchboard breaker trips when geyser runs.", {"area": "bathroom", "component": "switchboard", "issue_type": "power_trip", "symptoms": ["power_trip"]}),
        (ComplaintCategory.LIFT, "Lift vibrating between floors", "Elevator shudders between floors 2 and 4.", {"area": "lift", "component": "lift_motor", "issue_type": "lift_vibration", "symptoms": ["lift_vibration"]}),
        (ComplaintCategory.CLEANING, "Corridor cleaning required", "Dust and litter in the hallway near staircase.", {"area": "corridor", "component": "unknown", "issue_type": "cleaning_issue", "symptoms": ["cleaning_issue"]}),
        (ComplaintCategory.STRUCTURAL, "Wall hairline crack", "Small crack visible on bedroom wall.", {"area": "bedroom", "component": "wall", "issue_type": "structural_crack", "symptoms": ["structural_crack"]}),
        (ComplaintCategory.SECURITY, "Side gate latch loose", "Parking side gate does not lock tightly.", {"area": "exterior", "component": "unknown", "issue_type": "security_issue", "symptoms": ["security_issue"]}),
    ],
    "ta": [
        (ComplaintCategory.DRAINAGE, "குளியலறை வடிகால் அடைப்பு", "குளியலறை வடிகாலில் தண்ணீர் மெதுவாக செல்கிறது.", {"area": "bathroom", "component": "drain", "issue_type": "drain_blockage", "symptoms": ["drain_blockage", "slow_drainage"]}),
        (ComplaintCategory.PLUMBING, "சமையலறை குழாய் கசிவு", "சமையலறை சிங்க் கீழ் குழாயில் தண்ணீர் கசிகிறது.", {"area": "kitchen", "component": "pipe", "issue_type": "pipe_leak", "symptoms": ["pipe_leak"]}),
        (ComplaintCategory.ELECTRICAL, "மின்சாரம் அடிக்கடி துண்டிக்கிறது", "சுவிட்ச்போர்டு MCB அடிக்கடி டிரிப் ஆகிறது.", {"area": "bathroom", "component": "switchboard", "issue_type": "power_trip", "symptoms": ["power_trip"]}),
        (ComplaintCategory.CLEANING, "நடைபாதை சுத்தம் வேண்டும்", "நடைபாதையில் தூசி சேர்ந்துள்ளது.", {"area": "corridor", "component": "unknown", "issue_type": "cleaning_issue", "symptoms": ["cleaning_issue"]}),
    ],
    "te": [
        (ComplaintCategory.DRAINAGE, "బాత్రూమ్ డ్రైన్ జామ్", "బాత్రూమ్ డ్రైన్ నుండి నీరు నెమ్మదిగా వెళ్తోంది.", {"area": "bathroom", "component": "drain", "issue_type": "slow_drainage", "symptoms": ["slow_drainage"]}),
        (ComplaintCategory.PLUMBING, "వంటగది పైప్ లీక్", "వంటగది సింక్ కింద పైప్ నుండి నీరు లీక్ అవుతోంది.", {"area": "kitchen", "component": "pipe", "issue_type": "pipe_leak", "symptoms": ["pipe_leak"]}),
        (ComplaintCategory.ELECTRICAL, "కరెంట్ ట్రిప్ అవుతోంది", "గీజర్ వేసినప్పుడు MCB ట్రిప్ అవుతోంది.", {"area": "bathroom", "component": "switchboard", "issue_type": "power_trip", "symptoms": ["power_trip"]}),
    ],
    "hi": [
        (ComplaintCategory.DRAINAGE, "बाथरूम की नाली जाम", "बाथरूम नाली से पानी धीरे-धीरे निकल रहा है।", {"area": "bathroom", "component": "drain", "issue_type": "slow_drainage", "symptoms": ["slow_drainage"]}),
        (ComplaintCategory.PLUMBING, "रसोई पाइप रिसाव", "रसोई सिंक के नीचे पाइप से पानी टपक रहा है।", {"area": "kitchen", "component": "pipe", "issue_type": "pipe_leak", "symptoms": ["pipe_leak"]}),
        (ComplaintCategory.ELECTRICAL, "एमसीबी बार-बार ट्रिप", "गीजर चलाने पर स्विचबोर्ड ट्रिप हो रहा है।", {"area": "bathroom", "component": "switchboard", "issue_type": "power_trip", "symptoms": ["power_trip"]}),
    ],
    "ml": [
        (ComplaintCategory.DRAINAGE, "കുളിമുറി ഓട അടഞ്ഞു", "കുളിമുറി ഓടയിൽ വെള്ളം കെട്ടിക്കിടക്കുന്നു.", {"area": "bathroom", "component": "drain", "issue_type": "drain_blockage", "symptoms": ["drain_blockage"]}),
        (ComplaintCategory.PLUMBING, "അടുക്കള പൈപ്പ് ചോർച്ച", "അടുക്കള സിങ്കിന് താഴെ പൈപ്പിൽ വെള്ളം ചോരുന്നു.", {"area": "kitchen", "component": "pipe", "issue_type": "pipe_leak", "symptoms": ["pipe_leak"]}),
        (ComplaintCategory.ELECTRICAL, "MCB ട്രിപ്പാകുന്നു", "വാട്ടർ ഹീറ്റർ ഓൺ ചെയ്യുമ്പോൾ MCB ട്രിപ്പാകുന്നു.", {"area": "bathroom", "component": "switchboard", "issue_type": "power_trip", "symptoms": ["power_trip"]}),
    ],
    "mixed": [
        (ComplaintCategory.OTHER, "Issue near flat", "Please check water problem sometime tomorrow.", {"area": "unknown", "component": "unknown", "issue_type": "other", "symptoms": []}),
        (ComplaintCategory.PLUMBING, "Water issue", "Paani aa raha hai near wall.", {"area": "unknown", "component": "wall", "issue_type": "other", "symptoms": []}),
    ],
}

_WORKER_ROLES = ("Plumber", "Electrician", "Technician", "Drainage Specialist", "Lift Engineer")
_WORKER_NAMES = ("Ramesh K", "Senthil M", "Vijay P", "Arun S", "Mahesh R", "Deepak N")


def _guard_non_production() -> None:
    if settings.environment.strip().lower() == "production":
        raise RuntimeError("Refusing to run QA seed script in production environment.")


def _cleanup_qa_storage() -> int:
    storage_dir = Path(settings.upload_storage_dir)
    if not storage_dir.exists():
        return 0
    removed = 0
    for f in storage_dir.glob(f"{QA_STORAGE_PREFIX}*"):
        try:
            f.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def cleanup_qa_data(db: Session) -> dict[str, int]:
    """Delete ONLY @propmind.qa users and all cascaded records plus qa_* images."""
    _guard_non_production()
    qa_users = list(
        db.execute(select(User).where(User.email.like(f"%{QA_DOMAIN}"))).scalars().all()
    )
    deleted_users = len(qa_users)
    for user in qa_users:
        if user.role == UserRole.OWNER:
            db.delete(user)
    db.flush()
    db.execute(delete(User).where(User.email.like(f"%{QA_DOMAIN}")))
    db.commit()
    removed_files = _cleanup_qa_storage()
    return {"deleted_users": deleted_users, "removed_files": removed_files}


def _make_sample_png(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=color).save(buf, format="PNG")
    return buf.getvalue()


def seed_qa_dataset(db: Session) -> dict[str, int]:
    """Create the deterministic 10-property, 300-unit, 200-tenant, 505-complaint QA dataset."""
    _guard_non_production()
    cleanup_qa_data(db)

    now = datetime.now(UTC)
    hashed_pw = hash_password(QA_PASSWORD)
    rng = random.Random(20261220)

    # 2 QA Owners (5 properties each)
    owners: list[User] = []
    for idx, email in enumerate(QA_OWNER_EMAILS, start=1):
        owner = User(
            full_name=f"QA Owner {idx}",
            email=email,
            phone_number=f"+91980000000{idx}",
            hashed_password=hashed_pw,
            role=UserRole.OWNER,
            preferred_language="ta" if idx == 1 else "en",
            is_active=True,
        )
        db.add(owner)
        db.flush()
        owners.append(owner)

    # 10 properties, 30 units each (2 blocks x 5 floors x 3 units) = 300 units
    all_units: list[ApartmentUnit] = []
    all_tenants_with_unit: list[tuple[User, Property, ApartmentUnit]] = []
    tenant_counter = 0

    for p_idx in range(1, 11):
        owner = owners[0] if p_idx <= 5 else owners[1]
        prop = Property(
            owner_id=owner.id,
            property_name=f"QA Residency {p_idx:02d}",
            property_type=PropertyType.RESIDENTIAL_COMPLEX,
            address=f"{p_idx} QA Test Avenue",
            city="Chennai" if p_idx % 2 == 1 else "Bengaluru",
            state="Tamil Nadu" if p_idx % 2 == 1 else "Karnataka",
            postal_code=f"6000{p_idx:02d}",
            total_floors=5,
            description="Synthetic QA dataset property — safe to delete.",
        )
        db.add(prop)
        db.flush()

        prop_units: list[ApartmentUnit] = []
        blocks: list[BuildingBlock] = []
        for b_name, prefix in (("Tower A", "A"), ("Tower B", "B")):
            block = BuildingBlock(
                property_id=prop.id,
                block_name=b_name,
                total_floors=5,
            )
            db.add(block)
            db.flush()
            blocks.append(block)

            for floor in range(1, 6):
                for flat in range(1, 4):
                    unit = ApartmentUnit(
                        property_id=prop.id,
                        block_id=block.id,
                        unit_number=f"{prefix}-{floor}0{flat}",
                        floor_number=floor,
                        bedrooms=2 if flat % 2 == 1 else 3,
                        bathrooms=Decimal("2.0"),
                        area_sqft=Decimal("1100.00"),
                    )
                    db.add(unit)
                    db.flush()
                    prop_units.append(unit)
                    all_units.append(unit)

        # Explicit infrastructure stack on Tower A 01-series for odd properties only
        if p_idx % 2 == 1:
            stack = InfrastructureGroup(
                property_id=prop.id,
                block_id=blocks[0].id,
                name=f"QA-P{p_idx}-Stack-D1",
                group_type=InfrastructureGroupType.DRAINAGE_STACK,
                notes="Synthetic stack for QA testing.",
            )
            db.add(stack)
            db.flush()
            for u in prop_units:
                if u.unit_number.startswith("A-") and u.unit_number.endswith("01"):
                    db.add(
                        UnitInfrastructureLink(
                            property_id=prop.id,
                            unit_id=u.id,
                            group_id=stack.id,
                        )
                    )
            db.flush()

        # 20 active tenants per property = 200 tenants
        for u in prop_units[:20]:
            tenant_counter += 1
            lang = ("en", "ta", "te", "hi", "ml")[tenant_counter % 5]
            tenant = User(
                full_name=f"QA Tenant {tenant_counter:03d}",
                email=f"qa.tenant.{tenant_counter:03d}{QA_DOMAIN}",
                phone_number=f"+9198001{tenant_counter:05d}",
                hashed_password=hashed_pw,
                role=UserRole.TENANT,
                preferred_language=lang,
                is_active=True,
            )
            db.add(tenant)
            db.flush()
            db.add(
                TenantAssignment(
                    tenant_user_id=tenant.id,
                    property_id=prop.id,
                    unit_id=u.id,
                    onboarded_by_owner_id=owner.id,
                    move_in_date=(now - timedelta(days=200)).date(),
                    is_active=True,
                )
            )
            all_tenants_with_unit.append((tenant, prop, u))
    db.flush()

    # Exact language distribution: 150 en, 100 ta, 75 te, 75 hi, 50 ml, 55 mixed = 505 complaints
    lang_plan: list[str] = (
        ["en"] * 150
        + ["ta"] * 100
        + ["te"] * 75
        + ["hi"] * 75
        + ["ml"] * 50
        + ["mixed"] * 55
    )
    rng.shuffle(lang_plan)

    storage_dir = Path(settings.upload_storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True)
    statuses = [
        ComplaintStatus.OPEN,
        ComplaintStatus.ACKNOWLEDGED,
        ComplaintStatus.IN_PROGRESS,
        ComplaintStatus.RESOLVED,
        ComplaintStatus.CLOSED,
    ]
    priorities = list(ComplaintPriority)

    attachments_created = 0
    assignments_created = 0

    for idx, lang_bucket in enumerate(lang_plan):
        tenant, prop, unit = all_tenants_with_unit[idx % len(all_tenants_with_unit)]
        cat, title, desc, symptoms = rng.choice(_LANG_TEMPLATES[lang_bucket])
        status = statuses[idx % len(statuses)]
        days_ago = rng.uniform(0.1, 140.0)
        ts = now - timedelta(days=days_ago)
        stored_lang = "en" if lang_bucket == "mixed" else lang_bucket

        worker_name = None
        worker_phone = None
        worker_role = None
        scheduled_visit = None
        if idx < 60:
            worker_name = _WORKER_NAMES[idx % len(_WORKER_NAMES)]
            worker_phone = f"+9197000{idx:05d}"
            worker_role = _WORKER_ROLES[idx % len(_WORKER_ROLES)]
            scheduled_visit = now + timedelta(days=rng.randint(1, 5))
            assignments_created += 1

        c = Complaint(
            tenant_user_id=tenant.id,
            property_id=prop.id,
            unit_id=unit.id,
            title=title,
            description=desc,
            category=cat,
            priority=priorities[idx % len(priorities)],
            status=status,
            preferred_language=stored_lang,
            original_language=stored_lang,
            normalized_title=title if stored_lang == "en" else f"Normalized {cat.value.lower()} issue",
            normalized_description=desc,
            normalized_symptoms=symptoms,
            normalization_status=(
                ComplaintNormalizationStatus.SKIPPED
                if lang_bucket == "mixed"
                else ComplaintNormalizationStatus.NORMALIZED
            ),
            owner_language_title=None,
            owner_language_description=None,
            owner_language_code="ta" if prop.owner_id == owners[0].id else "en",
            translation_status=ComplaintTranslationStatus.PENDING,
            is_demo_data=True,
            assigned_worker_name=worker_name,
            assigned_worker_phone=worker_phone,
            assigned_worker_role=worker_role,
            scheduled_visit_at=scheduled_visit,
            created_at=ts,
            updated_at=ts,
        )
        db.add(c)
        db.flush()

        # First 50 complaints receive synthetic PNG attachments
        if idx < 50:
            png_bytes = _make_sample_png(((idx * 17) % 255, (idx * 31) % 255, 180))
            key = f"{QA_STORAGE_PREFIX}{c.id.hex}.png"
            (storage_dir / key).write_bytes(png_bytes)
            db.add(
                ComplaintAttachment(
                    complaint_id=c.id,
                    original_filename=f"qa_sample_{idx + 1}.png",
                    storage_key=key,
                    mime_type="image/png",
                    file_size_bytes=len(png_bytes),
                )
            )
            attachments_created += 1

    db.commit()
    return {
        "owners": len(owners),
        "properties": 10,
        "units": len(all_units),
        "tenants": len(all_tenants_with_unit),
        "complaints": len(lang_plan),
        "attachments": attachments_created,
        "worker_assignments": assignments_created,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage isolated PropMind AI QA dataset.")
    parser.add_argument("--cleanup", action="store_true", help="Remove only @propmind.qa data.")
    args = parser.parse_args()

    if SessionLocal is None:
        raise RuntimeError("Database engine is not initialized.")

    with SessionLocal() as db:
        if args.cleanup:
            summary = cleanup_qa_data(db)
            print(f"QA cleanup complete: {summary}")
        else:
            summary = seed_qa_dataset(db)
            print(f"QA dataset seeded: {summary}")


if __name__ == "__main__":
    main()
