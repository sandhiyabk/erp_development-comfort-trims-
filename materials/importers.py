"""Excel/CSV import for material master data.

Flow:
  1. ``read_material_rows`` turns an uploaded .xlsx/.csv file into a list of
     dicts keyed by MaterialForm field names (blank cells become ``""``).
  2. ``import_materials`` validates each row through the shared MaterialForm
     and saves every valid row as a DRAFT via ``services.create_draft_material``
     (keeping the state machine and ActivityLog intact). Invalid rows are
     reported individually; valid rows are still saved.
  3. ``build_template_xlsx`` / ``build_template_csv`` produce downloadable
     starter files whose headers match the parser.
"""

import csv
import io
import re
from dataclasses import dataclass, field

from django.core.exceptions import PermissionDenied

from accounts.models import Profile, get_profile
from materials import services
from materials.forms import FIELD_LABELS, MaterialForm

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


# ---------------------------------------------------------------------------
# Field / header metadata
# ---------------------------------------------------------------------------
# Template headers are the friendly labels defined on MaterialForm, so the
# download template and the manual-entry form always agree. The parser also
# accepts raw field names as headers.
TEMPLATE_LABELS = FIELD_LABELS

# One realistic starter row for the templates.
TEMPLATE_ROW = {
    "company_id": "COAT",
    "description": "Door Trim Panel RH",
    "material_type": "FIN",
    "base_uom": "PCE",
    "old_material_number": "",
    "customer_material_number": "",
    "division": "10",
    "gross_weight": "",
    "net_weight": "",
    "weight_unit": "",
    "volume": "",
    "volume_unit": "",
    "hsn_sac": "8708290000",
    "deletion_flag": "",
    "sales_org": "1000",
    "delivering_plant": "PL01",
    "sales_unit": "",
    "item_category_group": "NORM",
    "account_assignment_group": "01",
    "tax_classification": "1",
    "profit_center": "",
    "mrp_group": "",
    "mrp_type": "PD",
    "mrp_controller": "001",
    "abc_indicator": "",
    "lot_size": "100",
    "procurement_type": "F",
    "special_procurement": "",
    "planned_delivery_days": "",
    "in_house_production_days": "",
    "gr_processing_days": "",
    "safety_stock": "",
    "total_replenishment_lead_time": "",
    "period_indicator": "",
    "currency_code": "INR",
    "value_group": "V01",
    "price_type": "S",
    "price_unit": "",
    "total_value": "",
    "tax_price": "",
    "valuation_category": "",
    "valuation_type": "",
    "material_ledger_active": "TRUE",
}

FIELD_NAMES = list(MaterialForm.Meta.fields)

# Normalized (lowercase, punctuation -> underscore) name/label -> field name.
HEADER_ALIASES = {"hsn_sac_code": "hsn_sac"}  # from the "HSN/SAC Code" label


def _normalize(value):
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def _build_header_map():
    mapping = {}
    for name in FIELD_NAMES:
        mapping.setdefault(_normalize(name), name)
        label = TEMPLATE_LABELS.get(name)
        if label:
            mapping.setdefault(_normalize(label), name)
    mapping.update({_normalize(k): v for k, v in HEADER_ALIASES.items()})
    return mapping


_FIELD_BY_NORM = _build_header_map()


def _cell_to_text(value):
    """Normalise a raw cell to the text shape the form expects."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _map_headers(headers):
    """Return {column_index: form_field_name} for recognizable headers."""
    mapping = {}
    for idx, raw in enumerate(headers):
        field_name = _FIELD_BY_NORM.get(_normalize(raw))
        if field_name:
            mapping[idx] = field_name
    return mapping


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def _read_xlsx(fileobj):
    from openpyxl import load_workbook

    workbook = load_workbook(fileobj, read_only=True, data_only=True)
    try:
        worksheet = workbook.active
        iterator = worksheet.iter_rows(values_only=True)
        try:
            header = next(iterator)
        except StopIteration:
            raise ValueError("The file is empty.")
        mapping = _map_headers(header)
        if not mapping:
            raise ValueError(
                "No recognizable columns found. Download the template and fill it in."
            )
        rows = []
        for rnum, cells in enumerate(iterator, start=2):
            row = {
                field_name: _cell_to_text(cells[idx])
                if idx < len(cells)
                else ""
                for idx, field_name in mapping.items()
            }
            if any(value for value in row.values()):
                rows.append(row)
        if not rows:
            raise ValueError("The file contains no data rows (header only).")
        return rows
    finally:
        workbook.close()


def _read_csv(fileobj):
    content = fileobj.read()
    if isinstance(content, bytes):
        try:
            content = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = content.decode("latin-1")
    reader = csv.reader(io.StringIO(content))
    try:
        header = next(reader)
    except StopIteration:
        raise ValueError("The file is empty.")
    mapping = _map_headers(header)
    if not mapping:
        raise ValueError(
            "No recognizable columns found. Download the template and fill it in."
        )
    rows = []
    for rnum, cells in enumerate(reader, start=2):
        if not cells or all(not cell.strip() for cell in cells):
            continue
        row = {
            field_name: _cell_to_text(cells[idx]) if idx < len(cells) else ""
            for idx, field_name in mapping.items()
        }
        rows.append(row)
    if not rows:
        raise ValueError("The file contains no data rows (header only).")
    return rows


def read_material_rows(fileobj, filename):
    """Parse an uploaded file into a list of {field: text} dicts.

    Raises ValueError for unsupported types / empty / unreadable files.
    """
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        return _read_xlsx(fileobj)
    if name.endswith(".csv"):
        return _read_csv(fileobj)
    raise ValueError("Unsupported file type. Please upload an .xlsx or .csv file.")


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
@dataclass
class ImportResult:
    total: int = 0
    created: int = 0
    failed: int = 0
    errors: list = field(default_factory=list)


def import_materials(rows, actor):
    """Validate every row and save valid ones as DRAFTs owned by ``actor``."""
    profile = get_profile(actor)
    if profile is None or profile.role != Profile.CREATOR:
        raise PermissionDenied("Only creators may import materials.")

    result = ImportResult(total=len(rows))
    failed_rows = set()
    for offset, raw in enumerate(rows):
        row_number = offset + 2  # data starts on row 2 (after the header)
        description = (raw.get("description") or "").strip()
        row = dict(raw)
        row.setdefault("company_id", "COAT")
        row.setdefault("material_ledger_active", "on")
        if not row.get("material_ledger_active"):
            row["material_ledger_active"] = "on"

        form = MaterialForm(data=row)
        if not form.is_valid():
            failed_rows.add(row_number)
            for field_name, messages in form.errors.items():
                label = (
                    form.fields[field_name].label
                    if field_name in form.fields
                    else "Form"
                )
                for message in messages:
                    result.errors.append(
                        {
                            "row": row_number,
                            "description": description,
                            "field": label,
                            "message": message,
                        }
                    )
            continue

        try:
            services.create_draft_material(actor, form)
            result.created += 1
        except Exception as exc:  # safety net - never drop a row silently
            failed_rows.add(row_number)
            result.errors.append(
                {
                    "row": row_number,
                    "description": description,
                    "field": "System",
                    "message": str(exc),
                }
            )

    result.failed = len(failed_rows)
    return result


# ---------------------------------------------------------------------------
# Template files
# ---------------------------------------------------------------------------
def build_template_xlsx():
    """Return an in-memory .xlsx workbook (BytesIO) for the starter template."""
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Materials"
    worksheet.append([TEMPLATE_LABELS[name] for name in FIELD_NAMES])
    worksheet.append([TEMPLATE_ROW.get(name, "") for name in FIELD_NAMES])
    for cell in worksheet[1]:
        cell.font = Font(bold=True)
    for idx in range(1, len(FIELD_NAMES) + 1):
        worksheet.column_dimensions[get_column_letter(idx)].width = 22
    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return buffer


def build_template_csv():
    """Return the starter template as a UTF-8 CSV string (with BOM)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([TEMPLATE_LABELS[name] for name in FIELD_NAMES])
    writer.writerow([TEMPLATE_ROW.get(name, "") for name in FIELD_NAMES])
    return "\ufeff" + buffer.getvalue()
