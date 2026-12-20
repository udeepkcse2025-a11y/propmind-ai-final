"""Deterministic, explainable recurring infrastructure issue detection engine.

Core rules:
- Strictly scoped to a single property.
- Never overwrites original complaint text.
- Never fabricates numeric confidence percentages.
- Never assumes vertically aligned apartments share a pipe.
- Separates unrelated issues (e.g., kitchen tap leak vs. bathroom drain blockage).
"""

import logging
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.complaint import (
    Complaint,
    ComplaintCategory,
    ComplaintNormalizationStatus,
    ComplaintStatus,
)
from app.models.infrastructure import InfrastructureGroup, UnitInfrastructureLink
from app.models.issue_cluster import (
    ClusterVerificationStatus,
    RecurringIssueCluster,
    RecurringIssueClusterComplaint,
)
from app.models.property import ApartmentUnit
from app.services.ai_provider import (
    AIDisabledError,
    AIMalformedOutputError,
    AIProviderError,
    AITimeoutError,
)
from app.services.complaint_normalizer import ComplaintNormalizerProvider

logger = logging.getLogger(__name__)

# Only active complaints participate in recurring shared-issue clustering
ACTIVE_COMPLAINT_STATUSES: tuple[ComplaintStatus, ...] = (
    ComplaintStatus.OPEN,
    ComplaintStatus.ACKNOWLEDGED,
    ComplaintStatus.IN_PROGRESS,
)

# Map concrete issue_types into semantically cohesive families.
# Complaints with different families or different areas are NEVER grouped together.
_ISSUE_TYPE_TO_FAMILY: dict[str, str] = {
    "drain_blockage": "drainage_flow",
    "slow_drainage": "drainage_flow",
    "sewage_backflow": "drainage_flow",
    "foul_odor": "drainage_flow",
    "tap_leak": "fixture_leak",
    "sink_leak": "fixture_leak",
    "shower_leak": "fixture_leak",
    "pipe_leak": "pipe_leak",
    "seepage": "seepage",
    "low_pressure": "water_pressure",
    "power_trip": "electrical_power",
    "wiring_spark": "electrical_wiring",
    "light_out": "electrical_lighting",
    "lift_stuck": "lift_operation",
    "lift_vibration": "lift_operation",
    "structural_crack": "structural_crack",
    "cleaning_issue": "cleaning",
    "security_issue": "security",
}

# Family-to-category compatibility (allows PLUMBING <-> DRAINAGE when symptoms truly match)
_WATER_CATEGORIES = frozenset({ComplaintCategory.PLUMBING, ComplaintCategory.DRAINAGE})
_FAMILY_CANONICAL_CATEGORY: dict[str, ComplaintCategory] = {
    "drainage_flow": ComplaintCategory.DRAINAGE,
    "fixture_leak": ComplaintCategory.PLUMBING,
    "pipe_leak": ComplaintCategory.PLUMBING,
    "seepage": ComplaintCategory.PLUMBING,
    "water_pressure": ComplaintCategory.PLUMBING,
    "electrical_power": ComplaintCategory.ELECTRICAL,
    "electrical_wiring": ComplaintCategory.ELECTRICAL,
    "electrical_lighting": ComplaintCategory.ELECTRICAL,
    "lift_operation": ComplaintCategory.LIFT,
    "structural_crack": ComplaintCategory.STRUCTURAL,
    "cleaning": ComplaintCategory.CLEANING,
    "security": ComplaintCategory.SECURITY,
}

# Deterministic English-only fallback rules (strict: never match generic words like "water" or "leak")
_EN_AREA_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bathroom", re.compile(r"\b(bathroom|washroom|bath|toilet|restroom)\b", re.IGNORECASE)),
    ("kitchen", re.compile(r"\b(kitchen|pantry)\b", re.IGNORECASE)),
    ("balcony", re.compile(r"\b(balcony|utility|terrace)\b", re.IGNORECASE)),
    ("corridor", re.compile(r"\b(corridor|hallway|staircase|lobby)\b", re.IGNORECASE)),
    ("lift", re.compile(r"\b(lift|elevator)\b", re.IGNORECASE)),
)

_EN_COMPONENT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("floor_drain", re.compile(r"\b(floor drain|nahani trap)\b", re.IGNORECASE)),
    ("drain", re.compile(r"\b(drain|drainage|sewer|sewage|gully)\b", re.IGNORECASE)),
    ("tap", re.compile(r"\b(tap|faucet)\b", re.IGNORECASE)),
    ("sink", re.compile(r"\b(sink|washbasin|basin)\b", re.IGNORECASE)),
    ("shower", re.compile(r"\b(shower)\b", re.IGNORECASE)),
    ("pipe", re.compile(r"\b(pipe|pipeline|riser|stack)\b", re.IGNORECASE)),
    ("ceiling", re.compile(r"\b(ceiling)\b", re.IGNORECASE)),
    ("wall", re.compile(r"\b(wall)\b", re.IGNORECASE)),
    ("switchboard", re.compile(r"\b(switchboard|mcb|breaker|socket|outlet)\b", re.IGNORECASE)),
)

_EN_ISSUE_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("sewage_backflow", "drainage_flow", re.compile(r"\b(backflow|backing up|overflowing drain|sewage overflow)\b", re.IGNORECASE)),
    ("drain_blockage", "drainage_flow", re.compile(r"\b(blocked drain|drain (?:is )?blocked|drain blockage|clogged drain|drain (?:is )?clogged|drain clog|choked drain|drain (?:is )?choked|drainage block|drainage clog)\b", re.IGNORECASE)),
    ("slow_drainage", "drainage_flow", re.compile(r"\b(slow drain|slow drainage|drains slowly|draining slowly|water standing in drain)\b", re.IGNORECASE)),
    ("foul_odor", "drainage_flow", re.compile(r"\b(foul smell|bad smell|sewage smell|foul odor|drain smell|stink)\b", re.IGNORECASE)),
    ("tap_leak", "fixture_leak", re.compile(r"\b(tap leak|tap is leaking|leaking tap|faucet leak|dripping tap|tap dripping)\b", re.IGNORECASE)),
    ("sink_leak", "fixture_leak", re.compile(r"\b(sink leak|sink is leaking|leaking sink|under sink leak)\b", re.IGNORECASE)),
    ("seepage", "seepage", re.compile(r"\b(seepage|damp patch|damp wall|wet ceiling|ceiling seepage)\b", re.IGNORECASE)),
    ("low_pressure", "water_pressure", re.compile(r"\b(low pressure|low water pressure|weak flow)\b", re.IGNORECASE)),
    ("power_trip", "electrical_power", re.compile(r"\b(power trip|mcb trip|breaker trip|frequent tripping)\b", re.IGNORECASE)),
    ("wiring_spark", "electrical_wiring", re.compile(r"\b(sparking|spark|short circuit)\b", re.IGNORECASE)),
    ("lift_vibration", "lift_operation", re.compile(r"\b(lift vibrat|elevator vibrat|lift stuck|elevator stuck|lift shudder)\b", re.IGNORECASE)),
    ("structural_crack", "structural_crack", re.compile(r"\b(wall crack|ceiling crack|structural crack)\b", re.IGNORECASE)),
)


@dataclass(frozen=True)
class NormalizedCandidate:
    """Extracted structured attributes used by the deterministic grouping engine."""

    complaint: Complaint
    area: str
    component: str
    issue_type: str
    issue_family: str
    symptoms: tuple[str, ...]
    language: str


@dataclass(frozen=True)
class DetectionSummary:
    """Summary returned by POST /api/owner/insights/detect."""

    property_id: uuid.UUID
    window_days: int
    complaints_evaluated: int
    normalized_count: int
    normalization_skipped_count: int
    normalization_failed_count: int
    clusters_created: int
    clusters_updated: int
    cluster_ids: tuple[uuid.UUID, ...]


def _extract_from_normalized_json(complaint: Complaint) -> NormalizedCandidate | None:
    """Read structured attributes stored by ComplaintNormalizer."""
    data = complaint.normalized_symptoms
    if not isinstance(data, dict):
        return None

    area = str(data.get("area") or "unknown").strip().lower()
    component = str(data.get("component") or "unknown").strip().lower()
    issue_type = str(data.get("issue_type") or "other").strip().lower()
    raw_symptoms = data.get("symptoms")

    issue_family = _ISSUE_TYPE_TO_FAMILY.get(issue_type)
    if issue_family is None or area == "unknown":
        return None

    symptoms: list[str] = []
    if isinstance(raw_symptoms, list):
        for s in raw_symptoms:
            if isinstance(s, str) and s.strip():
                symptoms.append(s.strip().lower())
    if not symptoms:
        symptoms.append(issue_type)

    # If the normalizer chose a more specific fixture issue_type (e.g. sink_leak)
    # while explicitly reporting the broader compatible symptom (e.g. pipe_leak),
    # prefer the shared pipe_leak family so genuinely matching leaks in the same area
    # (e.g. "Water leakage near kitchen sink" + "Water leakage in kitchen") group
    # together without ever merging leaks with drainage blockages or electrical issues.
    if issue_family == "fixture_leak" and "pipe_leak" in symptoms:
        issue_family = "pipe_leak"

    return NormalizedCandidate(
        complaint=complaint,
        area=area,
        component=component,
        issue_type=issue_type,
        issue_family=issue_family,
        symptoms=tuple(dict.fromkeys(symptoms)),
        language=complaint.original_language or complaint.preferred_language,
    )


def _extract_english_fallback(complaint: Complaint) -> NormalizedCandidate | None:
    """Strict English-only rule-based extraction when AI normalizer is disabled.

    Never matches generic words like 'water' or 'leak' alone.
    """
    lang = (complaint.original_language or complaint.preferred_language or "").lower()
    if not lang.startswith("en"):
        return None

    text = f"{complaint.title} {complaint.description}"
    area = "unknown"
    for candidate_area, pattern in _EN_AREA_PATTERNS:
        if pattern.search(text):
            area = candidate_area
            break

    component = "unknown"
    for candidate_comp, pattern in _EN_COMPONENT_PATTERNS:
        if pattern.search(text):
            component = candidate_comp
            break

    matched_issues: list[tuple[str, str]] = []
    for issue_type, issue_family, pattern in _EN_ISSUE_PATTERNS:
        if pattern.search(text):
            matched_issues.append((issue_type, issue_family))

    if not matched_issues or area == "unknown":
        return None

    primary_type, primary_family = matched_issues[0]
    symptoms = tuple(dict.fromkeys(item[0] for item in matched_issues))
    return NormalizedCandidate(
        complaint=complaint,
        area=area,
        component=component,
        issue_type=primary_type,
        issue_family=primary_family,
        symptoms=symptoms,
        language=lang,
    )


def _categories_compatible(
    category: ComplaintCategory,
    issue_family: str,
) -> bool:
    """Ensure complaint category is genuinely compatible with the symptom family.

    Allows PLUMBING <-> DRAINAGE interchangeability for water/drain families,
    while strictly rejecting cross-domain groupings (e.g. ELECTRICAL vs PLUMBING).
    """
    canonical = _FAMILY_CANONICAL_CATEGORY.get(issue_family)
    if canonical is None:
        return False
    if category == canonical:
        return True
    if issue_family == "seepage" and category == ComplaintCategory.STRUCTURAL:
        return True
    return category in _WATER_CATEGORIES and canonical in _WATER_CATEGORIES


def _format_cluster_title(area: str, issue_family: str) -> str:
    """Neutral title without asserting a specific unverified cause (e.g. no 'Pipe Leak')."""
    family_labels = {
        "drainage_flow": "drainage",
        "fixture_leak": "plumbing",
        "pipe_leak": "plumbing",
        "seepage": "water seepage",
        "water_pressure": "water pressure",
        "electrical_power": "electrical",
        "electrical_wiring": "electrical",
        "electrical_lighting": "lighting",
        "lift_operation": "lift",
        "structural_crack": "structural",
        "cleaning": "cleaning",
        "security": "security",
    }
    label = family_labels.get(issue_family, issue_family.replace("_", " "))
    if area and area != "unknown":
        area_label = area.replace("_", " ")
        return f"Possible shared {area_label} {label} issue"[:200]
    return f"Possible shared {label} issue"[:200]


def _format_time_span_detail(count: int, first_at: datetime, last_at: datetime) -> str:
    noun = "complaint" if count == 1 else "complaints"
    span_seconds = max((last_at - first_at).total_seconds(), 0)
    span_hours = span_seconds / 3600
    if span_hours < 1:
        mins = max(round(span_seconds / 60), 1)
        return f"{count} {noun} within {mins} {'minute' if mins == 1 else 'minutes'}"
    if span_hours < 48:
        hrs = max(round(span_hours), 1)
        return f"{count} {noun} within {hrs} {'hour' if hrs == 1 else 'hours'}"
    days = max(round(span_hours / 24), 1)
    return f"{count} {noun} within {days} {'day' if days == 1 else 'days'}"


def _compute_attention_level(
    *,
    distinct_unit_count: int,
    shared_infrastructure_link: bool,
    time_proximity: bool,
) -> str:
    """Rule-based heuristic attention level (HIGH / MEDIUM / LOW), NOT a probability."""
    if shared_infrastructure_link and time_proximity and distinct_unit_count >= 3:
        return "HIGH"
    if distinct_unit_count >= 3 or (distinct_unit_count == 2 and shared_infrastructure_link):
        return "MEDIUM"
    return "LOW"


def _count_historical_recurrences(
    *,
    db: Session,
    property_id: uuid.UUID,
    issue_family: str,
    block_id: uuid.UUID | None,
    group_unit_ids: set[uuid.UUID],
    now: datetime,
) -> int:
    """Count RESOLVED/CLOSED complaints of the same family in same block/group within 180 days."""
    hist_cutoff = now - timedelta(days=180)
    stmt = (
        select(Complaint)
        .options(joinedload(Complaint.unit))
        .where(
            Complaint.property_id == property_id,
            Complaint.created_at >= hist_cutoff,
            Complaint.status.in_((ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED)),
        )
    )
    rows = list(db.execute(stmt).scalars().unique().all())
    count = 0
    for c in rows:
        if block_id is not None and c.unit.block_id != block_id:
            continue
        if group_unit_ids and c.unit_id not in group_unit_ids:
            continue
        cand = (
            _extract_from_normalized_json(c)
            if c.normalization_status == ComplaintNormalizationStatus.NORMALIZED
            else _extract_english_fallback(c)
        )
        if cand is not None and cand.issue_family == issue_family:
            count += 1
    return count


async def normalize_pending_complaints(
    *,
    complaints: list[Complaint],
    normalizer: ComplaintNormalizerProvider,
    db: Session,
) -> tuple[int, int, int]:
    """Best-effort normalization of PENDING/FAILED complaints.

    Never overwrites original title/description and never raises on provider errors.
    Returns (normalized_count, skipped_count, failed_count).
    """
    normalized_count = 0
    skipped_count = 0
    failed_count = 0

    for complaint in complaints:
        if complaint.normalization_status == ComplaintNormalizationStatus.NORMALIZED:
            continue

        try:
            result = await normalizer.normalize_complaint(
                title=complaint.title,
                description=complaint.description,
                category=complaint.category,
                language_hint=complaint.preferred_language,
            )
        except AIDisabledError:
            complaint.normalization_status = ComplaintNormalizationStatus.SKIPPED
            skipped_count += 1
            continue
        except (AITimeoutError, AIMalformedOutputError, AIProviderError) as exc:
            logger.warning(
                "Normalization failed for complaint=%s: %s",
                complaint.id,
                type(exc).__name__,
            )
            complaint.normalization_status = ComplaintNormalizationStatus.FAILED
            failed_count += 1
            continue

        complaint.original_language = result.original_language
        complaint.normalized_title = result.normalized_title
        complaint.normalized_description = result.normalized_description
        complaint.normalized_symptoms = result.to_symptoms_json()
        complaint.normalization_status = ComplaintNormalizationStatus.NORMALIZED
        normalized_count += 1

    db.flush()
    return normalized_count, skipped_count, failed_count


async def run_recurring_issue_detection(
    *,
    db: Session,
    property_id: uuid.UUID,
    normalizer: ComplaintNormalizerProvider,
    window_days: int = 30,
    now: datetime | None = None,
) -> DetectionSummary:
    """Run idempotent, explainable recurring issue detection for a single property."""
    effective_now = now or datetime.now(UTC)
    cutoff = effective_now - timedelta(days=window_days)

    complaints = list(
        db.execute(
            select(Complaint)
            .options(joinedload(Complaint.unit).joinedload(ApartmentUnit.block))
            .where(
                Complaint.property_id == property_id,
                Complaint.created_at >= cutoff,
                Complaint.status.in_(ACTIVE_COMPLAINT_STATUSES),
            )
            .order_by(Complaint.created_at.asc())
        )
        .scalars()
        .unique()
        .all()
    )

    normalized_count, skipped_count, failed_count = await normalize_pending_complaints(
        complaints=complaints,
        normalizer=normalizer,
        db=db,
    )

    # Load explicit topology links for this property ONLY
    groups = list(
        db.execute(
            select(InfrastructureGroup).where(
                InfrastructureGroup.property_id == property_id
            )
        )
        .scalars()
        .all()
    )
    groups_by_id = {g.id: g for g in groups}

    links = list(
        db.execute(
            select(UnitInfrastructureLink).where(
                UnitInfrastructureLink.property_id == property_id
            )
        )
        .scalars()
        .all()
    )
    unit_to_groups: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for link in links:
        unit_to_groups[link.unit_id].add(link.group_id)

    # Build normalized candidates (skip unparseable / generic-only complaints)
    buckets: dict[tuple[str, str], list[NormalizedCandidate]] = defaultdict(list)
    for complaint in complaints:
        candidate: NormalizedCandidate | None = None
        if complaint.normalization_status == ComplaintNormalizationStatus.NORMALIZED:
            candidate = _extract_from_normalized_json(complaint)
        elif complaint.normalization_status == ComplaintNormalizationStatus.SKIPPED:
            candidate = _extract_english_fallback(complaint)

        if candidate is None:
            continue
        if not _categories_compatible(complaint.category, candidate.issue_family):
            continue

        # Strictly group by (area, issue_family) — guarantees e.g. kitchen::fixture_leak
        # NEVER groups with bathroom::drainage_flow.
        buckets[(candidate.area, candidate.issue_family)].append(candidate)

    clusters_created = 0
    clusters_updated = 0
    touched_cluster_ids: list[uuid.UUID] = []

    for (area, issue_family), items in sorted(buckets.items()):
        distinct_units = {item.complaint.unit_id for item in items}
        # Must involve at least 2 DISTINCT apartment units
        if len(distinct_units) < 2:
            continue

        canonical_category = _FAMILY_CANONICAL_CATEGORY[issue_family]

        # Check whether ALL affected units share an explicit InfrastructureGroup
        shared_group_ids: set[uuid.UUID] | None = None
        for unit_id in distinct_units:
            u_groups = unit_to_groups.get(unit_id, set())
            if shared_group_ids is None:
                shared_group_ids = set(u_groups)
            else:
                shared_group_ids &= u_groups

        matched_group: InfrastructureGroup | None = None
        if shared_group_ids:
            chosen_id = min(shared_group_ids, key=str)
            matched_group = groups_by_id.get(chosen_id)

        distinct_blocks = {
            item.complaint.unit.block_id
            for item in items
            if item.complaint.unit.block_id is not None
        }
        common_block_id = next(iter(distinct_blocks)) if len(distinct_blocks) == 1 else None

        scope_token = (
            f"infra:{matched_group.id}"
            if matched_group is not None
            else f"prop:{common_block_id or 'all'}"
        )
        cluster_key = f"{canonical_category.value}:{area}:{issue_family}:{scope_token}"

        # Gather factual evidence
        unit_numbers = sorted({item.complaint.unit.unit_number for item in items})
        languages = sorted({item.language for item in items if item.language})
        common_symptoms = sorted(
            {sym for item in items for sym in item.symptoms}
        )
        first_at = min(item.complaint.created_at for item in items)
        last_at = max(item.complaint.created_at for item in items)
        has_demo = any(item.complaint.is_demo_data for item in items)

        within_7_days = (last_at - first_at) <= timedelta(days=7)
        shared_infra_matched = matched_group is not None
        same_block_matched = common_block_id is not None
        multi_lang_matched = len(languages) >= 2
        group_unit_ids = (
            {link.unit_id for link in links if link.group_id == matched_group.id}
            if matched_group is not None
            else set()
        )
        hist_count = _count_historical_recurrences(
            db=db,
            property_id=property_id,
            issue_family=issue_family,
            block_id=common_block_id,
            group_unit_ids=group_unit_ids,
            now=effective_now,
        )
        time_detail = _format_time_span_detail(len(items), first_at, last_at)
        evidence_signals: list[dict[str, object]] = [
            {
                "key": "same_issue_family",
                "label": "Same issue family",
                "matched": True,
                "detail": issue_family.replace("_", " / "),
            },
            {
                "key": "same_area",
                "label": "Same area",
                "matched": area != "unknown",
                "detail": area.replace("_", " ") if area != "unknown" else "area unknown",
            },
            {
                "key": "same_block_or_tower",
                "label": "Same block / tower",
                "matched": same_block_matched,
                "detail": (
                    items[0].complaint.unit.block.block_name
                    if same_block_matched and items[0].complaint.unit.block is not None
                    else "Multiple or unassigned blocks"
                ),
            },
            {
                "key": "shared_infrastructure_link",
                "label": "Shared infrastructure link",
                "matched": shared_infra_matched,
                "detail": (
                    f"{matched_group.name} ({matched_group.group_type.value})"
                    if matched_group is not None
                    else "Unverified — no common stack link"
                ),
            },
            {
                "key": "time_proximity",
                "label": "Time proximity",
                "matched": within_7_days,
                "detail": time_detail,
            },
            {
                "key": "multi_language",
                "label": "Multi-language",
                "matched": multi_lang_matched,
                "detail": ", ".join(lang.upper() for lang in languages) or "Single language",
            },
            {
                "key": "historical_recurrence",
                "label": "Historical recurrence",
                "matched": hist_count > 0,
                "detail": (
                    f"{hist_count} resolved/closed matching complaint(s) in last 180 days"
                    if hist_count > 0
                    else "No resolved matching complaints in last 180 days"
                ),
            },
        ]
        # Rule-based heuristic, NOT a probability.
        attention_level = _compute_attention_level(
            distinct_unit_count=len(distinct_units),
            shared_infrastructure_link=shared_infra_matched,
            time_proximity=within_7_days,
        )

        reasons: list[str] = [
            (
                f"{len(distinct_units)} distinct apartments ({', '.join(unit_numbers)}) "
                f"reported similar {area.replace('_', ' ')} "
                f"{issue_family.replace('_', ' ')} symptoms."
            ),
            f"Common normalized symptoms: {', '.join(s.replace('_', ' ') for s in common_symptoms)}.",
            (
                f"Submitted within {window_days}-day window "
                f"({first_at.date().isoformat()} to {last_at.date().isoformat()})."
            ),
        ]
        if len(languages) > 1:
            reasons.append(
                f"Matched across multiple languages: {', '.join(lang.upper() for lang in languages)}."
            )
        if matched_group is not None:
            reasons.append(
                f"All affected units share explicit infrastructure link: "
                f"{matched_group.name} ({matched_group.group_type.value})."
            )
        else:
            reasons.append(
                "Shared infrastructure connection is unverified: affected units do not "
                "all share an explicit infrastructure group link (floor/block alignment "
                "alone does not confirm a shared pipe)."
            )

        existing = db.execute(
            select(RecurringIssueCluster).where(
                RecurringIssueCluster.property_id == property_id,
                RecurringIssueCluster.cluster_key == cluster_key,
            )
        ).scalar_one_or_none()

        if existing is None:
            cluster = RecurringIssueCluster(
                property_id=property_id,
                block_id=common_block_id,
                infrastructure_group_id=matched_group.id if matched_group is not None else None,
                category=canonical_category,
                cluster_key=cluster_key,
                title=_format_cluster_title(area, issue_family),
                common_symptoms=common_symptoms,
                grouping_reasons=reasons,
                evidence_signals=evidence_signals,
                attention_level=attention_level,
                first_complaint_at=first_at,
                last_complaint_at=last_at,
                verification_status=ClusterVerificationStatus.POSSIBLE_SHARED_ISSUE,
                is_demo_data=has_demo,
            )
            db.add(cluster)
            db.flush()
            clusters_created += 1
        else:
            # Preserve owner DISMISSED and CONFIRMED decisions on repeated runs,
            # while reopening previously RESOLVED clusters if 2+ distinct units
            # have matching active complaints again.
            if existing.verification_status == ClusterVerificationStatus.RESOLVED:
                existing.verification_status = ClusterVerificationStatus.POSSIBLE_SHARED_ISSUE
            existing.block_id = common_block_id
            existing.infrastructure_group_id = (
                matched_group.id if matched_group is not None else None
            )
            existing.common_symptoms = common_symptoms
            existing.grouping_reasons = reasons
            existing.evidence_signals = evidence_signals
            existing.attention_level = attention_level
            existing.title = _format_cluster_title(area, issue_family)
            existing.first_complaint_at = min(existing.first_complaint_at, first_at)
            existing.last_complaint_at = max(existing.last_complaint_at, last_at)
            existing.is_demo_data = existing.is_demo_data or has_demo
            cluster = existing
            clusters_updated += 1

        # Idempotently attach complaint evidence links
        existing_complaint_ids = set(
            db.execute(
                select(RecurringIssueClusterComplaint.complaint_id).where(
                    RecurringIssueClusterComplaint.cluster_id == cluster.id,
                    RecurringIssueClusterComplaint.property_id == property_id,
                )
            )
            .scalars()
            .all()
        )
        for item in items:
            if item.complaint.id not in existing_complaint_ids:
                db.add(
                    RecurringIssueClusterComplaint(
                        cluster_id=cluster.id,
                        complaint_id=item.complaint.id,
                        property_id=property_id,
                    )
                )

        touched_cluster_ids.append(cluster.id)

    # Auto-resolve existing POSSIBLE_SHARED_ISSUE clusters if fewer than 2 distinct
    # units still have an active complaint linked. Never overwrite DISMISSED or CONFIRMED.
    open_clusters = list(
        db.execute(
            select(RecurringIssueCluster)
            .where(
                RecurringIssueCluster.property_id == property_id,
                RecurringIssueCluster.verification_status
                == ClusterVerificationStatus.POSSIBLE_SHARED_ISSUE,
            )
        )
        .scalars()
        .all()
    )
    for open_cluster in open_clusters:
        if open_cluster.id in touched_cluster_ids:
            continue
        active_unit_ids = set(
            db.execute(
                select(Complaint.unit_id)
                .join(
                    RecurringIssueClusterComplaint,
                    RecurringIssueClusterComplaint.complaint_id == Complaint.id,
                )
                .where(
                    RecurringIssueClusterComplaint.cluster_id == open_cluster.id,
                    RecurringIssueClusterComplaint.property_id == property_id,
                    Complaint.status.in_(ACTIVE_COMPLAINT_STATUSES),
                )
            )
            .scalars()
            .all()
        )
        if len(active_unit_ids) < 2:
            open_cluster.verification_status = ClusterVerificationStatus.RESOLVED
            clusters_updated += 1

    db.commit()

    return DetectionSummary(
        property_id=property_id,
        window_days=window_days,
        complaints_evaluated=len(complaints),
        normalized_count=normalized_count,
        normalization_skipped_count=skipped_count,
        normalization_failed_count=failed_count,
        clusters_created=clusters_created,
        clusters_updated=clusters_updated,
        cluster_ids=tuple(touched_cluster_ids),
    )
