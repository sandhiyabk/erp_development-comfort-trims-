"""Reports / Activity view.

Single source of truth: the same view serves the full page at /reports/ and
the off-canvas drawer partial (when requested with ?drawer=1 via HTMX).
"""

from django.contrib import auth
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render

from materials.models import ActivityLog


@login_required
def reports(request):
    queryset = (
        ActivityLog.objects.select_related("actor", "material")
        .order_by("-created_at")
    )

    actor_id = request.GET.get("actor", "").strip()
    verb = request.GET.get("verb", "").strip()
    if actor_id:
        queryset = queryset.filter(actor_id=actor_id)
    if verb:
        queryset = queryset.filter(verb=verb)

    paginator = Paginator(queryset, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    users = auth.get_user_model().objects.filter(
        profile__isnull=False
    ).order_by("username")

    context = {
        "page_obj": page_obj,
        "users": users,
        "verbs": ActivityLog.Verb.choices,
        "filter_actor": actor_id,
        "filter_verb": verb,
    }

    if getattr(request, "htmx", None) and request.GET.get("drawer"):
        return render(request, "activity/partials/drawer.html", context)
    return render(request, "activity/reports.html", context)
