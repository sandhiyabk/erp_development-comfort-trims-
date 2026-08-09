"""Template helpers for the manual-entry form's tab layout."""

from django import template

register = template.Library()

# Field name -> tab group. Kept in sync with MaterialForm.Meta.fields order.
FIELD_TABS = {}
for _name in [
    "company_id", "description", "material_type", "base_uom",
    "old_material_number", "customer_material_number", "division",
    "gross_weight", "net_weight", "weight_unit", "volume", "volume_unit",
    "hsn_sac", "deletion_flag",
]:
    FIELD_TABS[_name] = "general"
for _name in [
    "sales_org", "delivering_plant", "sales_unit", "item_category_group",
    "account_assignment_group", "tax_classification", "profit_center",
]:
    FIELD_TABS[_name] = "sales"
for _name in [
    "mrp_group", "mrp_type", "mrp_controller", "abc_indicator", "lot_size",
    "procurement_type", "special_procurement", "planned_delivery_days",
    "in_house_production_days", "gr_processing_days", "safety_stock",
    "total_replenishment_lead_time", "period_indicator",
]:
    FIELD_TABS[_name] = "planning"
for _name in [
    "currency_code", "value_group", "price_type", "price_unit", "total_value",
    "tax_price", "valuation_category", "valuation_type",
    "material_ledger_active",
]:
    FIELD_TABS[_name] = "finance"

WIDE_FIELDS = {"description", "profit_center"}


@register.filter
def tab_of(field_name):
    return FIELD_TABS.get(field_name, "general")


@register.filter
def is_wide(field_name):
    return field_name in WIDE_FIELDS
