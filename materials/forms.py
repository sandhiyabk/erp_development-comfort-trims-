"""MaterialForm - full field + form-level validation.

Every validation rule from the build brief lives here so it can be shared by:
  1. the per-field inline (blur) validation endpoint,
  2. the full-form submit (summary + inline together),
  3. the tab-switching partials (bound data without surfacing errors).
"""

import re

from django import forms
from django.core.exceptions import ValidationError as DjangoValidationError
from django.forms import ValidationError

from .models import Material

HSN_SAC_RE = re.compile(r"^\d{10}$")

# Fields that are managed by the system/service layer and never editable.
NON_EDITABLE = [
    "material_no",
    "status",
    "creator",
    "approver",
    "created_at",
    "updated_at",
    "submitted_at",
    "approved_at",
    "rejected_at",
    "total_stock",
]

# Friendly labels applied to the manual-entry form and reused by the bulk
# upload template/parser so both surfaces stay consistent.
FIELD_LABELS = {
    "company_id": "Company ID",
    "description": "Description",
    "material_type": "Material Type",
    "base_uom": "Base Unit of Measure",
    "old_material_number": "Old Material Number",
    "customer_material_number": "Customer Material Number",
    "division": "Division",
    "gross_weight": "Gross Weight",
    "net_weight": "Net Weight",
    "weight_unit": "Weight Unit",
    "volume": "Volume",
    "volume_unit": "Volume Unit",
    "hsn_sac": "HSN/SAC Code",
    "deletion_flag": "Deletion Flag",
    "sales_org": "Sales Org",
    "delivering_plant": "Delivering Plant",
    "sales_unit": "Sales Unit",
    "item_category_group": "Item Category Group",
    "account_assignment_group": "Account Assignment Group",
    "tax_classification": "Tax Classification",
    "profit_center": "Profit Center",
    "mrp_group": "MRP Group",
    "mrp_type": "MRP Type",
    "mrp_controller": "MRP Controller",
    "abc_indicator": "ABC Indicator",
    "lot_size": "Lot Size",
    "procurement_type": "Procurement Type",
    "special_procurement": "Special Procurement",
    "planned_delivery_days": "Planned Delivery Days",
    "in_house_production_days": "In-House Production Days",
    "gr_processing_days": "GR Processing Days",
    "safety_stock": "Safety Stock",
    "total_replenishment_lead_time": "Total Replenishment Lead Time",
    "period_indicator": "Period Indicator",
    "currency_code": "Currency Code",
    "value_group": "Value Group",
    "price_type": "Price Type",
    "price_unit": "Price Unit",
    "total_value": "Total Value",
    "tax_price": "Tax Price",
    "valuation_category": "Valuation Category",
    "valuation_type": "Valuation Type",
    "material_ledger_active": "Material Ledger Active",
}


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = [
            # General
            "company_id",
            "description",
            "material_type",
            "base_uom",
            "old_material_number",
            "customer_material_number",
            "division",
            "gross_weight",
            "net_weight",
            "weight_unit",
            "volume",
            "volume_unit",
            "hsn_sac",
            "deletion_flag",
            # Sales
            "sales_org",
            "delivering_plant",
            "sales_unit",
            "item_category_group",
            "account_assignment_group",
            "tax_classification",
            "profit_center",
            # Planning
            "mrp_group",
            "mrp_type",
            "mrp_controller",
            "abc_indicator",
            "lot_size",
            "procurement_type",
            "special_procurement",
            "planned_delivery_days",
            "in_house_production_days",
            "gr_processing_days",
            "safety_stock",
            "total_replenishment_lead_time",
            "period_indicator",
            # Finance
            "currency_code",
            "value_group",
            "price_type",
            "price_unit",
            "total_value",
            "tax_price",
            "valuation_category",
            "valuation_type",
            "material_ledger_active",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["company_id"].initial = "COAT"
        for name, label in FIELD_LABELS.items():
            self.fields[name].label = label
        self._attach_htmx_validation()

    def _attach_htmx_validation(self):
        """Attach inline-validation attributes to every editable widget.

        Each input blur-posts just its own value to the per-field validation
        endpoint and swaps the response into its ``#field-err-<name>`` slot.
        """
        from django.urls import reverse

        endpoint = reverse("materials:field_validate")
        for name, field in self.fields.items():
            widget = field.widget
            widget.attrs.setdefault("class", "input")
            if isinstance(field, forms.BooleanField):
                widget.attrs.setdefault("hx-trigger", "change")
            else:
                widget.attrs.setdefault("hx-trigger", "blur")
            widget.attrs.setdefault("hx-post", endpoint)
            widget.attrs.setdefault("hx-target", f"#field-err-{name}")
            widget.attrs.setdefault("hx-swap", "innerHTML")

    # --- Field-level validation -------------------------------------------
    def clean_hsn_sac(self):
        value = (self.cleaned_data.get("hsn_sac") or "").strip()
        if not HSN_SAC_RE.match(value):
            raise ValidationError("HSN/SAC must be exactly 10 numeric digits.")
        return value

    def _non_negative(self, field_name, label):
        value = self.cleaned_data.get(field_name)
        if value is not None and value < 0:
            raise ValidationError(f"{label} must be 0 or greater.")
        return value

    def clean_gross_weight(self):
        return self._non_negative("gross_weight", "Gross weight")

    def clean_net_weight(self):
        return self._non_negative("net_weight", "Net weight")

    def clean_volume(self):
        return self._non_negative("volume", "Volume")

    def clean_price_unit(self):
        return self._non_negative("price_unit", "Price unit")

    def clean_total_value(self):
        return self._non_negative("total_value", "Total value")

    def clean_tax_price(self):
        return self._non_negative("tax_price", "Tax price")

    # --- Form-level validation --------------------------------------------
    def clean(self):
        cleaned = super().clean()
        self._validate_weight_consistency(cleaned)
        return cleaned

    def _validate_weight_consistency(self, cleaned):
        """A weight value without a unit (and vice versa) is almost always a
        data-entry mistake; flag it early."""
        has_weight = cleaned.get("gross_weight") is not None or cleaned.get("net_weight") is not None
        has_unit = bool(cleaned.get("weight_unit"))
        if has_weight and not has_unit:
            raise ValidationError(
                "A weight was entered but no weight unit (G/KG) was selected."
            )
        if has_unit and not has_weight:
            raise ValidationError(
                "A weight unit was selected but no weight value was entered."
            )

    # --- Summary helper -----------------------------------------------------
    def summary_errors(self):
        """Return [(field_name, label, [messages]), ...] ordered by field order."""
        rows = []
        for field_name, field in self.fields.items():
            if field_name in self.errors:
                rows.append(
                    (field_name, field.label, self.errors[field_name])
                )
        if self.non_field_errors():
            rows.append(("__all__", "Form", self.non_field_errors()))
        return rows


def validate_single_field(field_name, value):
    """Validate one field in isolation for the inline-blur endpoint.

    Returns the list of error messages for that field (empty when valid).
    Missing required sibling fields are intentionally ignored here.
    """
    data = {field_name: value}
    form = MaterialForm(data=data)
    form.is_valid()
    return form.errors.get(field_name, [])


def to_validation_error(exc):
    """Normalise Django's ValidationError into the form's field-error shape."""
    if isinstance(exc, DjangoValidationError):
        return exc.messages[0] if exc.messages else str(exc)
    return str(exc)
