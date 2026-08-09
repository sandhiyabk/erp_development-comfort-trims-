from django.contrib import admin

from .models import ActivityLog, ApprovalAction, Material


class ApprovalActionInline(admin.TabularInline):
    model = ApprovalAction
    extra = 0
    readonly_fields = ("action", "actor", "reason", "created_at")


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = (
        "material_no",
        "description",
        "status",
        "material_type",
        "creator",
        "approver",
        "created_at",
        "updated_at",
    )
    list_filter = ("status", "material_type", "division")
    search_fields = ("material_no", "description", "hsn_sac")
    readonly_fields = (
        "material_no",
        "status",
        "creator",
        "approver",
        "created_at",
        "updated_at",
        "submitted_at",
        "approved_at",
        "rejected_at",
    )
    inlines = [ApprovalActionInline]


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("actor", "verb", "material", "detail", "created_at")
    list_filter = ("verb", "created_at")
    search_fields = ("actor__username", "detail")
    readonly_fields = ("material", "actor", "verb", "detail", "created_at")
