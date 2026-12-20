"""Tenant complaint submission/viewing and owner complaint management endpoints."""

import asyncio
import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql.base import ExecutableOption

from app.config import settings
from app.database import SessionLocal, get_db
from app.dependencies import require_role
from app.models.complaint import (
    ALLOWED_STATUS_TRANSITIONS,
    Complaint,
    ComplaintCategory,
    ComplaintPriority,
    ComplaintStatus,
    ComplaintTranslationStatus,
)
from app.models.property import ApartmentUnit, Property
from app.models.tenant import TenantAssignment
from app.models.user import User, UserRole
from app.schemas.complaint import (
    ComplaintAssignmentUpdateRequest,
    ComplaintCreateRequest,
    ComplaintResolutionConfirmRequest,
    ComplaintResponse,
    ComplaintStatusUpdateRequest,
    OwnerComplaintResponse,
)
from app.services.ai_provider import (
    AIDisabledError,
    AIMalformedOutputError,
    AIProviderError,
    AITimeoutError,
)
from app.services.complaint_normalizer import (
    ComplaintNormalizerProvider,
    DisabledComplaintNormalizerProvider,
    GeminiComplaintNormalizerProvider,
)
from app.services.complaint_translator import (
    ComplaintTranslatorProvider,
    DisabledComplaintTranslatorProvider,
    GeminiComplaintTranslatorProvider,
    base_language_code,
)
from app.services.issue_detection import run_recurring_issue_detection

logger = logging.getLogger(__name__)

tenant_router = APIRouter(prefix="/complaints", tags=["Complaints (Tenant)"])
owner_router = APIRouter(prefix="/owner/complaints", tags=["Complaints (Owner)"])

require_tenant = require_role(UserRole.TENANT)
require_owner = require_role(UserRole.OWNER)


def _complaint_load_options() -> tuple[ExecutableOption, ...]:
    return (
        joinedload(Complaint.tenant_user),
        joinedload(Complaint.property),
        joinedload(Complaint.unit).joinedload(ApartmentUnit.block),
    )


def _serialize_complaint(complaint: Complaint) -> ComplaintResponse:
    unit = complaint.unit
    block = unit.block
    return ComplaintResponse(
        id=complaint.id,
        tenant_user_id=complaint.tenant_user_id,
        property_id=complaint.property_id,
        property_name=complaint.property.property_name,
        unit_id=complaint.unit_id,
        unit_number=unit.unit_number,
        floor_number=unit.floor_number,
        block_name=block.block_name if block is not None else None,
        title=complaint.title,
        description=complaint.description,
        category=complaint.category,
        priority=complaint.priority,
        status=complaint.status,
        preferred_language=complaint.preferred_language,
        assigned_worker_name=complaint.assigned_worker_name,
        assigned_worker_phone=complaint.assigned_worker_phone,
        assigned_worker_role=complaint.assigned_worker_role,
        scheduled_visit_at=complaint.scheduled_visit_at,
        created_at=complaint.created_at,
        updated_at=complaint.updated_at,
    )


def get_complaint_translator_provider() -> ComplaintTranslatorProvider:
    """Return configured Gemini complaint translator or a safe disabled fallback."""
    secret = settings.gemini_api_key
    api_key = secret.get_secret_value().strip() if secret is not None else ""
    if not api_key:
        return DisabledComplaintTranslatorProvider()

    return GeminiComplaintTranslatorProvider(
        api_key=api_key,
        model=settings.gemini_vision_model,
        timeout_seconds=settings.ai_request_timeout_seconds,
    )


async def translate_complaint_for_owner(
    *,
    db: Session,
    complaint: Complaint,
    owner_language: str,
    translator: ComplaintTranslatorProvider,
) -> None:
    """Translate a complaint into the owner's preferred language without overwriting originals.

    Never raises provider/disabled/timeout errors.
    """
    src_base = base_language_code(complaint.original_language or complaint.preferred_language)
    tgt_base = base_language_code(owner_language)
    previous_lang = base_language_code(complaint.owner_language_code) if complaint.owner_language_code else None
    if previous_lang is not None and previous_lang != tgt_base:
        # Clear stale translation for a different owner language before re-translating
        complaint.owner_language_title = None
        complaint.owner_language_description = None
    complaint.owner_language_code = tgt_base

    if src_base == tgt_base:
        complaint.owner_language_title = None
        complaint.owner_language_description = None
        complaint.translation_status = ComplaintTranslationStatus.SKIPPED
        db.commit()
        return

    try:
        result = await translator.translate_complaint(
            title=complaint.title,
            description=complaint.description,
            source_language=src_base,
            target_language=tgt_base,
        )
    except AIDisabledError:
        complaint.translation_status = ComplaintTranslationStatus.SKIPPED
        db.commit()
        return
    except (AITimeoutError, AIMalformedOutputError, AIProviderError) as exc:
        logger.warning(
            "Complaint translation failed for complaint=%s: %s",
            complaint.id,
            type(exc).__name__,
        )
        complaint.translation_status = ComplaintTranslationStatus.FAILED
        db.commit()
        return

    complaint.owner_language_title = result.translated_title
    complaint.owner_language_description = result.translated_description
    complaint.owner_language_code = result.target_language
    complaint.translation_status = ComplaintTranslationStatus.DONE
    db.commit()


def _serialize_owner_complaint(complaint: Complaint) -> OwnerComplaintResponse:
    base = _serialize_complaint(complaint)
    tenant = complaint.tenant_user
    return OwnerComplaintResponse(
        **base.model_dump(),
        tenant_name=tenant.full_name,
        tenant_email=tenant.email,
        tenant_phone=tenant.phone_number,
        owner_language_title=complaint.owner_language_title,
        owner_language_description=complaint.owner_language_description,
        owner_language_code=complaint.owner_language_code,
        translation_status=complaint.translation_status,
    )


# ---------------------------------------------------------------------------
# Tenant endpoints
# ---------------------------------------------------------------------------


def _auto_translate_and_detect(complaint_id: uuid.UUID, property_id: uuid.UUID) -> None:
    """Best-effort background translation (first) followed by recurring issue detection."""
    if SessionLocal is None:
        return
    translator = get_complaint_translator_provider()
    try:
        with SessionLocal() as tx_db:
            loaded = tx_db.execute(
                select(Complaint)
                .join(Property, Complaint.property_id == Property.id)
                .options(joinedload(Complaint.property).joinedload(Property.owner))
                .where(Complaint.id == complaint_id)
            ).scalar_one_or_none()
            if loaded is not None and loaded.property.owner is not None:
                asyncio.run(
                    translate_complaint_for_owner(
                        db=tx_db,
                        complaint=loaded,
                        owner_language=loaded.property.owner.preferred_language,
                        translator=translator,
                    )
                )
    except (SQLAlchemyError, RuntimeError, ValueError) as exc:
        logger.warning(
            "Background translation failed for complaint=%s: %s",
            complaint_id,
            type(exc).__name__,
        )
    # Always run detection even if translation failed or was skipped
    _auto_detect_for_property(property_id)


def _auto_detect_for_property(property_id: uuid.UUID) -> None:
    """Best-effort background recurring issue detection after complaint creation."""
    if SessionLocal is None:
        return
    secret = settings.gemini_api_key
    api_key = secret.get_secret_value().strip() if secret is not None else ""
    normalizer: ComplaintNormalizerProvider = (
        GeminiComplaintNormalizerProvider(
            api_key=api_key,
            model=settings.gemini_vision_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
        )
        if api_key
        else DisabledComplaintNormalizerProvider()
    )
    try:
        with SessionLocal() as bg_db:
            asyncio.run(
                run_recurring_issue_detection(
                    db=bg_db,
                    property_id=property_id,
                    normalizer=normalizer,
                    window_days=30,
                )
            )
    except (SQLAlchemyError, RuntimeError, ValueError) as exc:
        logger.warning(
            "Background detection failed for property=%s: %s",
            property_id,
            type(exc).__name__,
        )


@tenant_router.post(
    "",
    response_model=ComplaintResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a complaint for the authenticated tenant's assigned unit",
)
def create_complaint(
    payload: ComplaintCreateRequest,
    background_tasks: BackgroundTasks,
    current_tenant: User = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Create a complaint linked strictly to the tenant's active assignment."""
    active_assignment = db.execute(
        select(TenantAssignment).where(
            TenantAssignment.tenant_user_id == current_tenant.id,
            TenantAssignment.is_active.is_(True),
        )
    ).scalar_one_or_none()

    if active_assignment is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must have an active apartment assignment to submit a complaint.",
        )

    complaint = Complaint(
        tenant_user_id=current_tenant.id,
        property_id=active_assignment.property_id,
        unit_id=active_assignment.unit_id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        priority=ComplaintPriority.MEDIUM,
        status=ComplaintStatus.OPEN,
        preferred_language=payload.preferred_language or current_tenant.preferred_language,
    )
    db.add(complaint)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to submit complaint with the provided data.",
        ) from exc

    loaded = db.execute(
        select(Complaint)
        .options(*_complaint_load_options())
        .where(Complaint.id == complaint.id)
    ).scalar_one()
    background_tasks.add_task(_auto_translate_and_detect, complaint.id, complaint.property_id)
    return _serialize_complaint(loaded)


@tenant_router.get(
    "/my",
    response_model=list[ComplaintResponse],
    status_code=status.HTTP_200_OK,
    summary="List complaints submitted by the authenticated tenant",
)
def list_my_complaints(
    current_tenant: User = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> list[ComplaintResponse]:
    """Return all complaints belonging to the authenticated tenant, newest first."""
    stmt = (
        select(Complaint)
        .options(*_complaint_load_options())
        .where(Complaint.tenant_user_id == current_tenant.id)
        .order_by(Complaint.created_at.desc())
    )
    complaints = db.execute(stmt).scalars().unique().all()
    return [_serialize_complaint(item) for item in complaints]


@tenant_router.get(
    "/{complaint_id}",
    response_model=ComplaintResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single complaint owned by the authenticated tenant",
)
def get_my_complaint(
    complaint_id: uuid.UUID,
    current_tenant: User = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Return a complaint only if it belongs to the authenticated tenant."""
    complaint = db.execute(
        select(Complaint)
        .options(*_complaint_load_options())
        .where(
            Complaint.id == complaint_id,
            Complaint.tenant_user_id == current_tenant.id,
        )
    ).scalar_one_or_none()

    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found.",
        )
    return _serialize_complaint(complaint)


@tenant_router.post(
    "/{complaint_id}/confirm-resolution",
    response_model=ComplaintResponse,
    status_code=status.HTTP_200_OK,
    summary="Confirm resolution (CLOSED) or report issue still unresolved (IN_PROGRESS)",
)
def confirm_complaint_resolution(
    complaint_id: uuid.UUID,
    payload: ComplaintResolutionConfirmRequest,
    background_tasks: BackgroundTasks,
    current_tenant: User = Depends(require_tenant),
    db: Session = Depends(get_db),
) -> ComplaintResponse:
    """Allow the complaint's tenant to confirm or reopen a RESOLVED complaint."""
    complaint = db.execute(
        select(Complaint)
        .options(*_complaint_load_options())
        .where(
            Complaint.id == complaint_id,
            Complaint.tenant_user_id == current_tenant.id,
        )
    ).scalar_one_or_none()

    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found.",
        )

    if complaint.status != ComplaintStatus.RESOLVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Only RESOLVED complaints can be confirmed or reopened "
                f"(current status: {complaint.status.value})."
            ),
        )

    complaint.status = (
        ComplaintStatus.CLOSED if payload.confirmed else ComplaintStatus.IN_PROGRESS
    )
    db.commit()
    db.refresh(complaint)
    reloaded = db.execute(
        select(Complaint)
        .options(*_complaint_load_options())
        .where(Complaint.id == complaint.id)
    ).scalar_one()
    background_tasks.add_task(_auto_detect_for_property, complaint.property_id)
    return _serialize_complaint(reloaded)


# ---------------------------------------------------------------------------
# Owner endpoints
# ---------------------------------------------------------------------------


@owner_router.get(
    "",
    response_model=list[OwnerComplaintResponse],
    status_code=status.HTTP_200_OK,
    summary="List complaints for properties owned by the authenticated owner",
)
async def list_owner_complaints(
    property_id: uuid.UUID | None = Query(default=None),
    category: ComplaintCategory | None = Query(default=None),
    priority: ComplaintPriority | None = Query(default=None),
    status_filter: ComplaintStatus | None = Query(default=None, alias="status"),
    current_owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
    translator: ComplaintTranslatorProvider = Depends(get_complaint_translator_provider),
) -> list[OwnerComplaintResponse]:
    """Return complaints strictly scoped to properties owned by the authenticated owner."""
    if property_id is not None:
        owned_prop = db.execute(
            select(Property.id).where(
                Property.id == property_id,
                Property.owner_id == current_owner.id,
            )
        ).scalar_one_or_none()
        if owned_prop is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Property not found.",
            )

    stmt = (
        select(Complaint)
        .join(Property, Complaint.property_id == Property.id)
        .options(*_complaint_load_options())
        .where(Property.owner_id == current_owner.id)
    )
    if property_id is not None:
        stmt = stmt.where(Complaint.property_id == property_id)
    if category is not None:
        stmt = stmt.where(Complaint.category == category)
    if priority is not None:
        stmt = stmt.where(Complaint.priority == priority)
    if status_filter is not None:
        stmt = stmt.where(Complaint.status == status_filter)

    stmt = stmt.order_by(Complaint.created_at.desc())
    complaints = list(db.execute(stmt).scalars().unique().all())
    owner_base = base_language_code(current_owner.preferred_language)
    for item in complaints:
        stored_base = base_language_code(item.owner_language_code) if item.owner_language_code else None
        if stored_base is not None and stored_base != owner_base:
            await translate_complaint_for_owner(
                db=db,
                complaint=item,
                owner_language=current_owner.preferred_language,
                translator=translator,
            )
    return [_serialize_owner_complaint(item) for item in complaints]


@owner_router.get(
    "/{complaint_id}",
    response_model=OwnerComplaintResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a complaint belonging to one of the authenticated owner's properties",
)
async def get_owner_complaint(
    complaint_id: uuid.UUID,
    current_owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
    translator: ComplaintTranslatorProvider = Depends(get_complaint_translator_provider),
) -> OwnerComplaintResponse:
    """Return a complaint only if it belongs to one of the owner's properties."""
    complaint = db.execute(
        select(Complaint)
        .join(Property, Complaint.property_id == Property.id)
        .options(*_complaint_load_options())
        .where(
            Complaint.id == complaint_id,
            Property.owner_id == current_owner.id,
        )
    ).scalar_one_or_none()

    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found.",
        )

    owner_base = base_language_code(current_owner.preferred_language)
    stored_base = base_language_code(complaint.owner_language_code) if complaint.owner_language_code else None
    if stored_base is not None and stored_base != owner_base:
        await translate_complaint_for_owner(
            db=db,
            complaint=complaint,
            owner_language=current_owner.preferred_language,
            translator=translator,
        )
    return _serialize_owner_complaint(complaint)


@owner_router.patch(
    "/{complaint_id}/status",
    response_model=OwnerComplaintResponse,
    status_code=status.HTTP_200_OK,
    summary="Update complaint lifecycle status for an owned property",
)
def update_complaint_status(
    complaint_id: uuid.UUID,
    payload: ComplaintStatusUpdateRequest,
    background_tasks: BackgroundTasks,
    current_owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
) -> OwnerComplaintResponse:
    """Transition a complaint's status if the transition is permitted."""
    complaint = db.execute(
        select(Complaint)
        .join(Property, Complaint.property_id == Property.id)
        .options(*_complaint_load_options())
        .where(
            Complaint.id == complaint_id,
            Property.owner_id == current_owner.id,
        )
    ).scalar_one_or_none()

    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found.",
        )

    allowed_next = ALLOWED_STATUS_TRANSITIONS[complaint.status]
    if payload.status not in allowed_next:
        allowed_labels = ", ".join(sorted(s.value for s in allowed_next)) or "none (terminal status)"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot transition complaint from {complaint.status.value} "
                f"to {payload.status.value}. Allowed next statuses: {allowed_labels}."
            ),
        )

    complaint.status = payload.status
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to update complaint status.",
        ) from exc

    db.refresh(complaint)
    reloaded = db.execute(
        select(Complaint)
        .options(*_complaint_load_options())
        .where(Complaint.id == complaint.id)
    ).scalar_one()
    background_tasks.add_task(_auto_detect_for_property, complaint.property_id)
    return _serialize_owner_complaint(reloaded)


@owner_router.patch(
    "/{complaint_id}/assignment",
    response_model=OwnerComplaintResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign a maintenance professional and scheduled visit time for an owned property",
)
def assign_maintenance_worker(
    complaint_id: uuid.UUID,
    payload: ComplaintAssignmentUpdateRequest,
    current_owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
) -> OwnerComplaintResponse:
    """Assign or update the maintenance professional for an owned property's complaint."""
    complaint = db.execute(
        select(Complaint)
        .join(Property, Complaint.property_id == Property.id)
        .options(*_complaint_load_options())
        .where(
            Complaint.id == complaint_id,
            Property.owner_id == current_owner.id,
        )
    ).scalar_one_or_none()

    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found.",
        )

    complaint.assigned_worker_name = payload.assigned_worker_name
    complaint.assigned_worker_phone = payload.assigned_worker_phone
    complaint.assigned_worker_role = payload.assigned_worker_role
    complaint.scheduled_visit_at = payload.scheduled_visit_at

    db.commit()
    db.refresh(complaint)
    reloaded = db.execute(
        select(Complaint)
        .options(*_complaint_load_options())
        .where(Complaint.id == complaint.id)
    ).scalar_one()
    return _serialize_owner_complaint(reloaded)


@owner_router.post(
    "/{complaint_id}/translate",
    response_model=OwnerComplaintResponse,
    status_code=status.HTTP_200_OK,
    summary="Translate (or retry translation of) a complaint into the owner's preferred language",
)
async def translate_owner_complaint(
    complaint_id: uuid.UUID,
    current_owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
    translator: ComplaintTranslatorProvider = Depends(get_complaint_translator_provider),
) -> OwnerComplaintResponse:
    """Retry translating an owned property's complaint into the authenticated owner's language."""
    complaint = db.execute(
        select(Complaint)
        .join(Property, Complaint.property_id == Property.id)
        .options(*_complaint_load_options())
        .where(
            Complaint.id == complaint_id,
            Property.owner_id == current_owner.id,
        )
    ).scalar_one_or_none()

    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found.",
        )

    await translate_complaint_for_owner(
        db=db,
        complaint=complaint,
        owner_language=current_owner.preferred_language,
        translator=translator,
    )

    reloaded = db.execute(
        select(Complaint)
        .options(*_complaint_load_options())
        .where(Complaint.id == complaint.id)
    ).scalar_one()
    return _serialize_owner_complaint(reloaded)
