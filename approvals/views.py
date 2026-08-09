"""Approvals queue + approve/reject actions."""

import json
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile, get_profile
from materials.models import Material
from materials import services


def _toast(message, level="success"):
    return json.dumps({"toast": {"message": message, "type": level}})


def _error_text(exc):
    if isinstance(exc, ValidationError):
        return exc.messages[0] if exc.messages else str(exc)
    return str(exc)


def _is_approver(request):
    profile = get_profile(request.user)
    return profile is not None and profile.role == Profile.APPROVER


def _row_partial(request, material, reject_error=None):
    return render(
        request,
        "approvals/partials/approval_row.html",
        {"material": material, "reject_error": reject_error},
    )


def _removed_row(material):
    """HTMX OOB payload that deletes a table row after a successful action."""
    response = HttpResponse(f'<tr id="row-{material.material_no}" hx-swap-oob="delete"></tr>')
    response["HX-Trigger"] = _toast("Action completed.")
    return response


@login_required
def approvals_list(request):
    if not _is_approver(request):
        raise PermissionDenied("Only approvers can access the approvals queue.")

    queryset = Material.objects.select_related("creator", "approver").filter(
        Q(status=Material.Status.PENDING)
        | Q(status=Material.Status.ACTIVE, approved_at__gte=timezone.now() - timedelta(days=7))
    ).annotate(
        queue_order=Case(
            When(status=Material.Status.PENDING, then=Value(0)),
            default=Value(1),
            output_field=IntegerField(),
        )
    ).order_by("queue_order", "-submitted_at")

    paginator = Paginator(queryset, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "approvals/approvals_list.html",
        {"page_obj": page_obj},
    )


@login_required
def approve(request, material_no):
    if not _is_approver(request):
        raise PermissionDenied("Only approvers may approve materials.")
    material = get_object_or_404(Material, material_no=material_no)

    if not getattr(request, "htmx", None):
        try:
            services.approve_material(material, request.user)
        except ValidationError as exc:
            return _non_htmx_failure(request, material, _error_text(exc))
        return _non_htmx_success(request, material, "Material approved.")

    try:
        services.approve_material(material, request.user)
    except ValidationError as exc:
        response = _row_partial(request, material)
        response["HX-Trigger"] = _toast(_error_text(exc), "error")
        return response
    except PermissionDenied:
        return HttpResponse(status=403)

    return _removed_row(material)


@login_required
def reject(request, material_no):
    if not _is_approver(request):
        raise PermissionDenied("Only approvers may reject materials.")
    material = get_object_or_404(Material, material_no=material_no)
    reason = request.POST.get("reason", "").strip()

    if not getattr(request, "htmx", None):
        try:
            services.reject_material(material, request.user, reason)
        except ValidationError as exc:
            return _non_htmx_failure(request, material, _error_text(exc))
        return _non_htmx_success(request, material, "Material rejected.")

    try:
        services.reject_material(material, request.user, reason)
    except ValidationError as exc:
        response = _row_partial(request, material, reject_error=_error_text(exc))
        response["HX-Trigger"] = _toast(_error_text(exc), "error")
        return response
    except PermissionDenied:
        return HttpResponse(status=403)

    return _removed_row(material)


def _non_htmx_success(request, material, message):
    from django.contrib import messages

    messages.success(request, message)
    return redirect("approvals:list")


def _non_htmx_failure(request, material, message):
    from django.contrib import messages

    messages.error(request, message)
    return redirect("approvals:list")
