"""Dashboard: stat cards, role-scoped quick actions, activity summary + bulk upload."""

from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounts.models import Profile, get_profile
from materials.importers import (
    MAX_UPLOAD_BYTES,
    build_template_csv,
    build_template_xlsx,
    import_materials,
    read_material_rows,
)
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


def _require_creator(request):
    if _role(request) != Profile.CREATOR:
        raise PermissionDenied("Only creators may import materials.")


@login_required
def upload_materials(request):
    """Bulk-import material drafts from an uploaded Excel/CSV file."""
    _require_creator(request)

    result = None
    error = None
    filename = ""
    if request.method == "POST":
        uploaded = request.FILES.get("file")
        if not uploaded:
            error = "Please choose an .xlsx or .csv file to upload."
        elif uploaded.size > MAX_UPLOAD_BYTES:
            error = "File is too large. Maximum size is 20 MB."
        else:
            try:
                rows = read_material_rows(uploaded, uploaded.name)
                result = import_materials(rows, request.user)
                filename = uploaded.name
            except ValueError as exc:
                error = str(exc)

    return render(
        request,
        "dashboard/upload.html",
        {"result": result, "error": error, "filename": filename},
    )


@login_required
def upload_template(request):
    """Download a starter .xlsx or .csv template with the expected headers."""
    _require_creator(request)
    fmt = request.GET.get("format", "xlsx").lower().lstrip(".")
    if fmt == "csv":
        content = build_template_csv()
        response = HttpResponse(
            content, content_type="text/csv; charset=utf-8"
        )
        response["Content-Disposition"] = (
            'attachment; filename="material_master_template.csv"'
        )
        return response
    buffer = build_template_xlsx()
    response = HttpResponse(
        buffer.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = (
        'attachment; filename="material_master_template.xlsx"'
    )
    return response
