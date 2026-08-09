"""Dashboard: stat cards, role-scoped quick actions, activity summary."""

from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone

from accounts.models import Profile, get_profile
from materials.models import ActivityLog, Material


def _role(request):
    profile = get_profile(request.user)
    return profile.role if profile else None


@login_required
def home(request):
    now = timezone.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_30 = now - timedelta(days=30)

    total_materials = Material.objects.count()
    pending_approval = Material.objects.filter(status=Material.Status.PENDING).count()
    drafts_in_progress = Material.objects.filter(status=Material.Status.DRAFT).count()
    approved_this_month = Material.objects.filter(
        status=Material.Status.ACTIVE, approved_at__gte=month_start
    ).count()

    activity = ActivityLog.objects
    activity_total = activity.count()
    activity_submitted_30d = activity.filter(
        verb__in=[ActivityLog.Verb.SUBMITTED, ActivityLog.Verb.RESUBMITTED],
        created_at__gte=last_30,
    ).count()
    activity_approved_30d = activity.filter(
        verb=ActivityLog.Verb.APPROVED, created_at__gte=last_30
    ).count()
    activity_rejected_30d = activity.filter(
        verb=ActivityLog.Verb.REJECTED, created_at__gte=last_30
    ).count()

    counts = dict(
        Material.objects.values_list("status").annotate(count=Count("id")).order_by()
    )
    status_breakdown = [
        (label, counts.get(value, 0)) for value, label in Material.Status.choices
    ]

    return render(
        request,
        "dashboard/dashboard.html",
        {
            "role": _role(request),
            "stats": {
                "total_materials": total_materials,
                "pending_approval": pending_approval,
                "drafts_in_progress": drafts_in_progress,
                "approved_this_month": approved_this_month,
            },
            "activity": {
                "total": activity_total,
                "submitted_30d": activity_submitted_30d,
                "approved_30d": activity_approved_30d,
                "rejected_30d": activity_rejected_30d,
            },
            "status_breakdown": status_breakdown,
        },
    )


@login_required
def upload_stub(request):
    """Non-goal placeholder: bulk upload is intentionally not implemented."""
    return render(request, "dashboard/upload_stub.html")
