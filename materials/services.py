"""State-machine service layer.

Views must call these functions to change material state; they must never
mutate ``material.status`` directly. Each function validates the actor's role
and the material's current status, then performs the update inside a
transaction while writing the matching ``ApprovalAction`` and ``ActivityLog``
rows. Rule violations raise ``PermissionDenied`` / ``ValidationError``.
"""

import secrets
import string

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from accounts.models import Profile, get_profile

from .models import ActivityLog, ApprovalAction, Material

User = get_user_model()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def generate_material_no():
    """Return a unique material number of the form ``R`` + 9 random digits."""
    alphabet = string.digits
    rng = secrets.SystemRandom()
    for _ in range(100):
        candidate = "R" + "".join(rng.choice(alphabet) for _ in range(9))
        if not Material.objects.filter(material_no=candidate).exists():
            return candidate
    raise RuntimeError("Could not generate a unique material number.")


def _require_role(actor, expected_role):
    profile = get_profile(actor)
    if profile is None:
        raise PermissionDenied("This account has no role assigned.")
    if profile.role != expected_role:
        raise PermissionDenied("You do not have permission to perform this action.")


def _require_owner(actor, material):
    if material.creator_id != actor.id:
        raise PermissionDenied("Only the creator of this material may do that.")


def _require_status(material, *allowed_statuses):
    if material.status not in allowed_statuses:
        raise ValidationError(
            f"Material {material.material_no} is '{material.get_status_display()}' "
            f"and cannot be changed from this state."
        )


def _record_action(material, actor, action, reason=""):
    ApprovalAction.objects.create(
        material=material, action=action, actor=actor, reason=reason
    )


def _record_activity(material, actor, verb, detail=""):
    ActivityLog.objects.create(material=material, actor=actor, verb=verb, detail=detail)


def _pick_approver():
    """Pick the approver with the fewest pending materials (round-robin)."""
    approver = (
        User.objects.filter(profile__role=Profile.APPROVER)
        .annotate(
            pending_count=Count("approved_materials", filter=Q(approved_materials__status="PENDING"))
        )
        .order_by("pending_count", "id")
        .first()
    )
    if approver is None:
        raise ValidationError("No approver is configured; submission cannot be routed.")
    return approver


def _approver_of_approval(material, actor):
    """Validate actor is an approver for approve/reject decisions."""
    _require_role(actor, Profile.APPROVER)
    _require_status(material, Material.Status.PENDING)


# ---------------------------------------------------------------------------
# Public service API
# ---------------------------------------------------------------------------
def create_draft_material(actor, form):
    """Persist a validated MaterialForm as a new DRAFT owned by ``actor``."""
    _require_role(actor, Profile.CREATOR)
    material = form.save(commit=False)
    material.creator = actor
    material.status = Material.Status.DRAFT
    material.material_no = generate_material_no()
    with transaction.atomic():
        material.save()
        _record_activity(
            material,
            actor,
            ActivityLog.Verb.CREATED_DRAFT,
            f"Created material {material.material_no}",
        )
    return material


def update_draft_material(material, actor, form):
    """Persist edits to a DRAFT or REJECTED material (owned by ``actor``)."""
    _require_role(actor, Profile.CREATOR)
    _require_owner(actor, material)
    _require_status(material, Material.Status.DRAFT, Material.Status.REJECTED)
    updated = form.save(commit=False)
    # Protected/system-managed fields are preserved, never overwritten by the form.
    updated.material_no = material.material_no
    updated.creator = material.creator
    updated.status = material.status
    updated.approver = material.approver
    with transaction.atomic():
        updated.save()
        _record_activity(updated, actor, ActivityLog.Verb.EDITED, "Material details updated")
    return updated


def submit_material(material, actor):
    """Move a DRAFT to PENDING and route it to an approver."""
    _require_role(actor, Profile.CREATOR)
    _require_owner(actor, material)
    _require_status(material, Material.Status.DRAFT)
    with transaction.atomic():
        material.status = Material.Status.PENDING
        material.submitted_at = timezone.now()
        material.approver = _pick_approver()
        material.save(update_fields=["status", "submitted_at", "approver", "updated_at"])
        _record_action(material, actor, ApprovalAction.Action.SUBMITTED)
        _record_activity(
            material, actor, ActivityLog.Verb.SUBMITTED, "Submitted for approval"
        )
    return material


def resubmit_material(material, actor):
    """Move a REJECTED material back to PENDING for a fresh review."""
    _require_role(actor, Profile.CREATOR)
    _require_owner(actor, material)
    _require_status(material, Material.Status.REJECTED)
    with transaction.atomic():
        material.status = Material.Status.PENDING
        material.submitted_at = timezone.now()
        material.rejected_at = None
        material.approver = _pick_approver()
        material.save(
            update_fields=["status", "submitted_at", "rejected_at", "approver", "updated_at"]
        )
        _record_action(material, actor, ApprovalAction.Action.RESUBMITTED)
        _record_activity(
            material, actor, ActivityLog.Verb.RESUBMITTED, "Resubmitted for approval"
        )
    return material


def approve_material(material, actor):
    """Approve a PENDING material; moves it to ACTIVE."""
    _approver_of_approval(material, actor)
    with transaction.atomic():
        material.status = Material.Status.ACTIVE
        material.approved_at = timezone.now()
        material.rejected_at = None
        material.approver = actor
        material.save(
            update_fields=["status", "approved_at", "rejected_at", "approver", "updated_at"]
        )
        _record_action(material, actor, ApprovalAction.Action.APPROVED)
        _record_activity(material, actor, ActivityLog.Verb.APPROVED, "Material approved")
    return material


def reject_material(material, actor, reason):
    """Reject a PENDING material. ``reason`` is mandatory."""
    _approver_of_approval(material, actor)
    if not reason or not reason.strip():
        raise ValidationError("A rejection reason is required.")
    reason = reason.strip()
    with transaction.atomic():
        material.status = Material.Status.REJECTED
        material.rejected_at = timezone.now()
        material.approver = actor
        material.save(
            update_fields=["status", "rejected_at", "approver", "updated_at"]
        )
        _record_action(material, actor, ApprovalAction.Action.REJECTED, reason)
        _record_activity(material, actor, ActivityLog.Verb.REJECTED, reason)
    return material


def delete_draft_material(material, actor):
    """Delete a DRAFT material. Only the owning creator may do this."""
    _require_role(actor, Profile.CREATOR)
    _require_owner(actor, material)
    _require_status(material, Material.Status.DRAFT)
    with transaction.atomic():
        detail = f"Deleted material {material.material_no} ({material.description})"
        material.delete()
        ActivityLog.objects.create(material=None, actor=actor, verb=ActivityLog.Verb.DELETED, detail=detail)
