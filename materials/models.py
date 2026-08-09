from django.conf import settings
from django.db import models


class Material(models.Model):
    """A Material Master record for Comfort Auto Trims."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PENDING = "PENDING", "Pending"
        ACTIVE = "ACTIVE", "Active"
        REJECTED = "REJECTED", "Rejected"
        INACTIVE = "INACTIVE", "Inactive"

    MATERIAL_TYPE_CHOICES = [
        ("RAW", "Raw Material"),
        ("SEMI", "Semi-Finished"),
        ("FIN", "Finished Product"),
        ("PACK", "Packaging"),
        ("STAT", "Statistics"),
    ]
    BASE_UOM_CHOICES = [
        ("M", "M"),
        ("KG", "KG"),
        ("PCE", "PCE"),
        ("L", "L"),
    ]
    DIVISION_CHOICES = [("10", "10"), ("20", "20"), ("30", "30")]
    WEIGHT_UNIT_CHOICES = [("G", "G"), ("KG", "KG")]
    VOLUME_UNIT_CHOICES = [("MTK", "MTK"), ("CMK", "CMK")]
    COMPANY_ID_CHOICES = [("COAT", "COAT — Comfort Auto Trims")]

    # --- Identity / status -------------------------------------------------
    material_no = models.CharField(max_length=10, unique=True, editable=False)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT
    )
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="materials_created",
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_materials",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True, editable=False)
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    rejected_at = models.DateTimeField(null=True, blank=True, editable=False)

    # --- General tab ---------------------------------------------------------
    company_id = models.CharField(max_length=10, choices=COMPANY_ID_CHOICES)
    description = models.CharField(max_length=50)
    material_type = models.CharField(max_length=10, choices=MATERIAL_TYPE_CHOICES)
    base_uom = models.CharField(max_length=5, choices=BASE_UOM_CHOICES)
    old_material_number = models.CharField(max_length=10, blank=True, default="")
    customer_material_number = models.CharField(max_length=16, blank=True, default="")
    division = models.CharField(max_length=5, choices=DIVISION_CHOICES)
    gross_weight = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True
    )
    net_weight = models.DecimalField(
        max_digits=12, decimal_places=3, null=True, blank=True
    )
    weight_unit = models.CharField(
        max_length=5, choices=WEIGHT_UNIT_CHOICES, blank=True, default=""
    )
    volume = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    volume_unit = models.CharField(
        max_length=5, choices=VOLUME_UNIT_CHOICES, blank=True, default=""
    )
    hsn_sac = models.CharField(max_length=10)
    deletion_flag = models.BooleanField(default=False)

    # --- Sales tab -----------------------------------------------------------
    sales_org = models.CharField(max_length=20)
    delivering_plant = models.CharField(max_length=20)
    sales_unit = models.CharField(max_length=10, blank=True, default="")
    item_category_group = models.CharField(max_length=20)
    account_assignment_group = models.CharField(max_length=20)
    tax_classification = models.CharField(max_length=10)
    profit_center = models.CharField(max_length=20, blank=True, default="")

    # --- Planning tab --------------------------------------------------------
    mrp_group = models.CharField(max_length=20, blank=True, default="")
    mrp_type = models.CharField(max_length=20)
    mrp_controller = models.CharField(max_length=20)
    abc_indicator = models.CharField(max_length=5, blank=True, default="")
    lot_size = models.PositiveIntegerField()
    procurement_type = models.CharField(max_length=20)
    special_procurement = models.CharField(max_length=20, blank=True, default="")
    planned_delivery_days = models.PositiveIntegerField(null=True, blank=True)
    in_house_production_days = models.PositiveIntegerField(null=True, blank=True)
    gr_processing_days = models.PositiveIntegerField(null=True, blank=True)
    safety_stock = models.PositiveIntegerField(null=True, blank=True)
    total_replenishment_lead_time = models.PositiveIntegerField(null=True, blank=True)
    period_indicator = models.CharField(max_length=10, blank=True, default="")

    # --- Finance tab ----------------------------------------------------------
    currency_code = models.CharField(max_length=10)
    value_group = models.CharField(max_length=20)
    price_type = models.CharField(max_length=20)
    price_unit = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    total_value = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    tax_price = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    total_stock = models.DecimalField(
        max_digits=18,
        decimal_places=3,
        null=True,
        blank=True,
        editable=False,
        help_text="System-calculated. Not user-editable in this phase.",
    )
    valuation_category = models.CharField(max_length=20, blank=True, default="")
    valuation_type = models.CharField(max_length=20, blank=True, default="")
    material_ledger_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["material_no"]),
        ]

    def __str__(self):
        return f"{self.material_no} — {self.description}"

    @property
    def is_draft(self):
        return self.status == self.Status.DRAFT

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def is_rejected(self):
        return self.status == self.Status.REJECTED

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE


class ApprovalAction(models.Model):
    """Audit trail of decisions taken on a material."""

    class Action(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted for approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        RESUBMITTED = "RESUBMITTED", "Resubmitted"

    material = models.ForeignKey(
        Material, on_delete=models.CASCADE, related_name="approval_actions"
    )
    action = models.CharField(max_length=15, choices=Action.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.material.material_no} {self.action} by {self.actor}"


class ActivityLog(models.Model):
    """Single source of activity data for the Reports view."""

    class Verb(models.TextChoices):
        CREATED_DRAFT = "CREATED_DRAFT", "Draft created"
        EDITED = "EDITED", "Edited"
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        RESUBMITTED = "RESUBMITTED", "Resubmitted"
        DELETED = "DELETED", "Deleted"

    material = models.ForeignKey(
        Material, on_delete=models.SET_NULL, null=True, blank=True, related_name="activities"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    verb = models.CharField(max_length=15, choices=Verb.choices)
    detail = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["verb", "created_at"])]

    def __str__(self):
        return f"{self.actor} {self.verb} {self.material_id or ''}"
