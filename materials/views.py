"""Views for the material list, detail, manual entry and inline validation."""

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.models import Profile, get_profile

from . import services
from .forms import MaterialForm, validate_single_field
from .models import Material

TABS = ["general", "sales", "planning", "finance"]


def _toast(message, level="success"):
    return json.dumps({"toast": {"message": message, "type": level}})


def _attach_toast(response, message, level="success"):
    response["HX-Trigger"] = _toast(message, level)
    return response


def _role(request):
    profile = get_profile(request.user)
    return profile.role if profile else None


def _material_or_404(material_no):
    return get_object_or_404(
        Material.objects.select_related("creator", "approver"), material_no=material_no
    )


def _detail_actions(material, user):
    """Compute the actions a given user may take on this material.

    Server-side truth for the toolbar; the template only renders what is here.
    """
    role = get_role_for_user(user)
    is_owner = material.creator_id == user.id
    actions = {"can_view": False, "can_edit": False, "can_submit": False,
               "can_delete": False, "can_resubmit": False,
               "can_approve": False, "can_reject": False}
    if role == Profile.APPROVER:
        actions["can_view"] = material.status != Material.Status.DRAFT
        if material.status == Material.Status.PENDING:
            actions["can_approve"] = True
            actions["can_reject"] = True
    elif role == Profile.CREATOR and is_owner:
        actions["can_view"] = True
        if material.status == Material.Status.DRAFT:
            actions["can_edit"] = True
            actions["can_submit"] = True
            actions["can_delete"] = True
        elif material.status == Material.Status.REJECTED:
            actions["can_edit"] = True
            actions["can_resubmit"] = True
        else:
            actions["can_view"] = True
    elif role == Profile.CREATOR:
        # Non-owner creators may still view non-draft materials.
        actions["can_view"] = material.status != Material.Status.DRAFT
    return actions


def get_role_for_user(user):
    profile = get_profile(user)
    return profile.role if profile else None


def _error_text(exc):
    if isinstance(exc, ValidationError):
        return exc.messages[0] if exc.messages else str(exc)
    return str(exc)


def _render_toolbar(request, material):
    return render(
        request,
        "materials/partials/detail_toolbar.html",
        {"material": material, "actions": _detail_actions(material, request.user)},
    )


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------
@login_required
def material_list(request):
    role = _role(request)
    queryset = Material.objects.select_related("creator", "approver").order_by("-updated_at")
    if role == Profile.APPROVER:
        queryset = queryset.exclude(status=Material.Status.DRAFT)

    status_filter = request.GET.get("status", "")
    if status_filter:
        queryset = queryset.filter(status=status_filter)

    search = request.GET.get("q", "").strip()
    if search:
        queryset = queryset.filter(
            Q(description__icontains=search) | Q(material_no__icontains=search)
        )

    paginator = Paginator(queryset, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    rows = [
        {"material": material, "actions": _detail_actions(material, request.user)}
        for material in page_obj
    ]

    status_choices = Material.Status.choices
    if role == Profile.APPROVER:
        status_choices = [c for c in status_choices if c[0] != Material.Status.DRAFT]

    return render(
        request,
        "materials/material_list.html",
        {
            "page_obj": page_obj,
            "rows": rows,
            "status_filter": status_filter,
            "search": search,
            "status_choices": status_choices,
            "is_approver": role == Profile.APPROVER,
        },
    )


# ---------------------------------------------------------------------------
# Detail
# ---------------------------------------------------------------------------
@login_required
def material_detail(request, material_no):
    material = _material_or_404(material_no)
    actions = _detail_actions(material, request.user)
    if not actions["can_view"]:
        raise PermissionDenied("You are not allowed to view this material.")
    history = material.approval_actions.select_related("actor").order_by("created_at")
    return render(
        request,
        "materials/material_detail.html",
        {
            "material": material,
            "actions": actions,
            "history": history,
        },
    )


# ---------------------------------------------------------------------------
# Create / Edit
# ---------------------------------------------------------------------------
@login_required
def material_create(request):
    if _role(request) != Profile.CREATOR:
        raise PermissionDenied("Only creators may create materials.")

    if request.method == "POST":
        form = MaterialForm(request.POST)
        if form.is_valid():
            material = services.create_draft_material(request.user, form)
            if getattr(request, "htmx", None):
                response = HttpResponse(status=204)
                response["HX-Redirect"] = reverse(
                    "materials:detail", args=[material.material_no]
                )
                return response
            messages.success(request, f"Draft {material.material_no} created.")
            return redirect("materials:detail", material_no=material.material_no)
        return _form_response(request, form, "create", None)

    form = MaterialForm()
    return _form_response(request, form, "create", None)


@login_required
def material_edit(request, material_no):
    material = _material_or_404(material_no)
    actions = _detail_actions(material, request.user)
    if not actions["can_edit"]:
        raise PermissionDenied("This material cannot be edited.")

    if request.method == "POST":
        form = MaterialForm(request.POST, instance=material)
        if form.is_valid():
            updated = services.update_draft_material(material, request.user, form)
            if getattr(request, "htmx", None):
                response = HttpResponse(status=204)
                response["HX-Redirect"] = reverse(
                    "materials:detail", args=[updated.material_no]
                )
                return response
            messages.success(request, "Material updated.")
            return redirect("materials:detail", material_no=updated.material_no)
        return _form_response(request, form, "edit", material)

    form = MaterialForm(instance=material)
    return _form_response(request, form, "edit", material)


def _form_response(request, form, mode, material):
    """Return either a full page (non-HTMX) or the form partial + OOB summary."""
    tabs = [("general", "General"), ("sales", "Sales"), ("planning", "Planning"), ("finance", "Finance")]
    if material is not None:
        form_action = reverse("materials:edit", args=[material.material_no])
    else:
        form_action = reverse("materials:create")
    base_ctx = {
        "form": form,
        "mode": mode,
        "material": material,
        "tabs": tabs,
        "active_tab": "general",
        "form_action": form_action,
    }
    if getattr(request, "htmx", None):
        ctx = {**base_ctx, "include_oob_summary": bool(form.errors)}
        return render(request, "materials/partials/material_form.html", ctx)
    return render(request, "materials/material_form.html", base_ctx)


# ---------------------------------------------------------------------------
# State-changing POST actions (submit / resubmit / delete)
# ---------------------------------------------------------------------------
@login_required
def material_submit(request, material_no):
    material = _material_or_404(material_no)
    try:
        services.submit_material(material, request.user)
    except (PermissionDenied, ValidationError) as exc:
        return _action_failure(request, material, _error_text(exc))
    return _toolbar_success(request, material, "Submitted for approval.")


@login_required
def material_resubmit(request, material_no):
    material = _material_or_404(material_no)
    try:
        services.resubmit_material(material, request.user)
    except (PermissionDenied, ValidationError) as exc:
        return _action_failure(request, material, _error_text(exc))
    return _toolbar_success(request, material, "Resubmitted for approval.")


@login_required
def material_delete(request, material_no):
    material = _material_or_404(material_no)
    try:
        services.delete_draft_material(material, request.user)
    except (PermissionDenied, ValidationError) as exc:
        return _action_failure(request, material, _error_text(exc))

    if getattr(request, "htmx", None):
        response = HttpResponse(status=204)
        response["HX-Redirect"] = reverse("materials:list")
        _attach_toast(response, "Material deleted.")
        return response
    messages.success(request, "Material deleted.")
    return redirect("materials:list")


def _toolbar_success(request, material, message):
    response = _render_toolbar(request, material)
    _attach_toast(response, message)
    return response


def _action_failure(request, material, message):
    if getattr(request, "htmx", None):
        response = _render_toolbar(request, material)
        _attach_toast(response, message, "error")
        return response
    messages.error(request, message)
    return redirect("materials:detail", material_no=material.material_no)


# ---------------------------------------------------------------------------
# Inline field validation + tab switching
# ---------------------------------------------------------------------------
@login_required
def field_validate(request):
    if request.method != "POST":
        return HttpResponse(status=405)
    field_name = next(
        (k for k in request.POST if k in MaterialForm.Meta.fields), None
    )
    if field_name is None:
        return HttpResponse(status=204)
    errors = validate_single_field(field_name, request.POST.get(field_name, ""))
    return render(
        request,
        "materials/partials/field_validation.html",
        {"field_errors": errors, "field_name": field_name},
    )


@login_required
def tab_partial(request, tab_name):
    if tab_name not in TABS:
        raise PermissionDenied
    data = request.POST or request.GET or None
    form = MaterialForm(data=data)
    return render(
        request,
        "materials/partials/tab.html",
        {"form": form, "active_tab": tab_name},
    )
