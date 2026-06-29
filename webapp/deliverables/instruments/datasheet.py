"""Instrument Datasheet XLSX Export — template fill with dynamic type-specific fields.

For every instrument/valve entity in the job:
  1. Clone the first sheet of universal_template.xlsx (the standard layout).
  2. Fill common-section cells (rows 2–27) using the fixed cell map — the
     template labels in those rows are designed to match those fields.
  3. Resolve the entity's type-specific fields via ids_schema.py (the same
     source the Bulk Review right-side panel uses), deduplicate by field path,
     and write both label and value into rows 28+ (two fields per row).
     Rows are inserted before the Notes section when the body overflows.
  4. All field values are resolved in a single dict pass per entity — no
     per-field resolver calls inside the write loop.

Zero duplicates: paths already covered by the common cell map are excluded
from the type-specific pass, and the type-specific pass deduplicates by path.
"""

import io
import logging
from copy import copy
from pathlib import Path
from typing import ClassVar, Dict, List, Optional, Tuple

from openpyxl import load_workbook, Workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.utils import column_index_from_string
from openpyxl.worksheet.page import PageMargins

from webapp.deliverables.base import Generator
from webapp.deliverables.canonical import CanonicalEntity, JobCanonical
from webapp.deliverables.ids_schema import get_ids_sections_for_type
from webapp.deliverables.registry import REGISTRY
from webapp.deliverables.template import TemplateConfig

log = logging.getLogger(__name__)

_TEMPLATE_PATH = Path(__file__).parent.parent / "universal_template.xlsx"


# ── Common-section cell map (rows 2–27) ───────────────────────────────────────
# Template labels in these rows are pre-printed and match the field semantics.
# Only the data cells are written here; label columns are left as-is.
# Keyed by Excel address → canonical field path.
_COMMON_CELL_MAP: Dict[str, str] = {
    # GENERAL (rows 2–7)
    "F2":  "tag",
    "F3":  "fields.service_description",
    "E4":  "pid_number",
    "J4":  "fields.location",
    "E5":  "fields.ids_area_classification",
    "J5":  "fields.ids_temp_class",
    "F6":  "fields.ids_ambient_temp_min",
    "H6":  "fields.ids_ambient_temp_max",
    "E7":  "fields.equipment_no",
    "J7":  "fields.ids_equipment_system",
    # CERTIFICATION (rows 8–9)
    "E8":  "fields.ids_nace_requirement",
    "J8":  "fields.ids_ibr_requirement",
    "E9":  "fields.ids_certification_special_requirement",
    "J9":  "fields.ids_sil_level_required",
    # PIPE LINE (rows 10–12)
    "F10": "fields.line_no",
    "F11": "fields.ids_line_size",
    "F12": "fields.ids_pipe_class",
    # PROCESS CONDITIONS (rows 13–23)
    "F13": "fields.ids_fluid_name",
    "F14": "fields.ids_fluid_state",
    "F15": "fields.ids_corrosive",
    "F16": "fields.ids_solidifying",
    "D18": "fields.ids_design_pressure_unit",
    "E18": "fields.ids_design_pressure_min",
    "F18": "fields.ids_design_pressure_nor",
    "G18": "fields.ids_design_pressure_max",
    "D19": "fields.ids_design_temp_unit",
    "E19": "fields.ids_design_temp_min",
    "F19": "fields.ids_design_temp_nor",
    "G19": "fields.ids_design_temp_max",
    "D21": "fields.ids_operating_pressure_unit",
    "E21": "fields.ids_operating_pressure_min",
    "F21": "fields.ids_operating_pressure_nor",
    "G21": "fields.ids_operating_pressure_max",
    "D22": "fields.ids_operating_temp_unit",
    "E22": "fields.ids_operating_temp_min",
    "F22": "fields.ids_operating_temp_nor",
    "G22": "fields.ids_operating_temp_max",
    "F23": "fields.ids_viscosity",
    "H23": "fields.ids_density",
    # RANGE (rows 25–27)
    "D25": "fields.ids_instrument_range_unit",
    "E25": "fields.ids_instrument_range_min",
    "G25": "fields.ids_instrument_range_max",
    "D26": "fields.ids_calibration_range_unit",
    "E26": "fields.ids_calibration_range_min",
    "G26": "fields.ids_calibration_range_max",
    "D27": "fields.ids_display_range_unit",
    "E27": "fields.ids_display_range_min",
    "G27": "fields.ids_display_range_max",
}

# Paths already covered by _COMMON_CELL_MAP — the dynamic pass skips these
# so the same field never appears twice on the same sheet.
_COMMON_PATHS: frozenset = frozenset(_COMMON_CELL_MAP.values())

# Vendor-dependent fields are stored under short keys in entity.fields but
# the cell map and IDS schema expect the `fields.ids_*` prefixed paths.
# This mapping bridges the two naming conventions so exports populate correctly.
_VENDOR_FIELD_ALIASES: Dict[str, str] = {
    "fields.piping_class":        "fields.ids_pipe_class",
    "fields.calb_range_min":      "fields.ids_calibration_range_min",
    "fields.calb_range_max":      "fields.ids_calibration_range_max",
    "fields.calb_range_unit":     "fields.ids_calibration_range_unit",
    "fields.measuring_range_min": "fields.ids_instrument_range_min",
    "fields.measuring_range_max": "fields.ids_instrument_range_max",
    "fields.measuring_range_unit":"fields.ids_instrument_range_unit",
    "fields.certification":       "fields.ids_certification_special_requirement",
}

# Vendor extras not in the IDS schema — appended as labelled rows in the
# dynamic section when they carry a value.
_VENDOR_EXTRAS: List[Tuple[str, str]] = [
    ("Power Supply Input",  "fields.power_in"),
    ("Power Supply Output", "fields.power_out"),
    ("Output Signal",       "fields.io_output"),
    ("Datasheet Ref",       "fields.datasheet_ref"),
]

# Template row layout.
_DYNAMIC_START_ROW = 28   # first row of the instrument-body section
_NOTES_START_ROW   = 58   # Notes section starts here; insert rows BEFORE this on overflow


# ── Helpers ───────────────────────────────────────────────────────────────────

def _safe_name(name: str) -> str:
    safe = "".join(c if c not in r"[]:*?/\\" else "_" for c in name)
    return safe[:31]


def _entity_to_value_dict(entity: CanonicalEntity) -> Dict[str, str]:
    """Resolve all entity field values in a single pass → {path: str_value}.

    Called once per entity; all cell writes use dict.get() — no repeated
    attribute-walk resolver calls inside the loop.
    """
    data: Dict[str, str] = {
        "tag":        entity.tag or "",
        "pid_number": entity.pid_number or "",
        "sub_class":  entity.sub_class or "",
    }
    for k, v in (entity.fields or {}).items():
        data[f"fields.{k}"] = str(v) if v is not None else ""
    # Bridge short storage keys → IDS schema paths so the cell map finds them
    for short_path, ids_path in _VENDOR_FIELD_ALIASES.items():
        if data.get(short_path):
            data.setdefault(ids_path, data[short_path])
    if entity.vendor_match:
        vm = entity.vendor_match
        data["vendor_match.vendor_name"]  = vm.vendor_name or ""
        data["vendor_match.product_name"] = vm.product_name or ""
        data["vendor_match.part_number"]  = vm.part_number or ""
        for k, v in (vm.catalog_fields or {}).items():
            data[f"vendor_match.catalog_fields.{k}"] = str(v) if v is not None else ""
    return data


def _all_dynamic_fields(entity: CanonicalEntity, value_dict: Dict[str, str] = None) -> List[Tuple[str, str]]:
    """Return [(label, path)] for every field NOT already in _COMMON_CELL_MAP.

    Iterates ALL sections returned by ids_schema (common + type-specific) —
    the same full field list shown in the Bulk Review right-side panel — and
    emits any path that has no fixed cell in rows 2–27.  This guarantees:
      total exported fields == total panel fields (zero missing, zero extras)

    Paths that DO have a fixed cell (_COMMON_PATHS) are already written by
    _fill_common(); skipping them here ensures each path appears exactly once.

    Vendor extras (power_in, power_out, io_output, datasheet_ref) are appended
    when they have a non-empty value in value_dict.
    """
    all_sections = get_ids_sections_for_type(entity.sub_class)
    seen: set = set()
    result: List[Tuple[str, str]] = []
    for section in all_sections:
        for field in section.fields:
            if field.path in seen:
                continue
            seen.add(field.path)
            if field.path in _COMMON_PATHS:
                continue  # already handled by the fixed cell map
            result.append((field.header, field.path))
    # Append vendor extras that carry a value but aren't in the IDS schema
    if value_dict:
        for label, path in _VENDOR_EXTRAS:
            if value_dict.get(path) and path not in seen and path not in _COMMON_PATHS:
                result.append((label, path))
    return result


def _safe_write(ws, row: int, col: int, value) -> None:
    """Write value to (row, col); if the cell is part of a merge, write to the anchor."""
    cell = ws.cell(row=row, column=col)
    if isinstance(cell, MergedCell):
        for mr in ws.merged_cells.ranges:
            if mr.min_row <= row <= mr.max_row and mr.min_col <= col <= mr.max_col:
                ws.cell(row=mr.min_row, column=mr.min_col).value = value
                return
    else:
        cell.value = value


def _fill_common(ws, value_dict: Dict[str, str]) -> None:
    """Write common-section cells (rows 2–27) using the static cell map."""
    for addr, path in _COMMON_CELL_MAP.items():
        col_str = "".join(c for c in addr if c.isalpha())
        row_int = int("".join(c for c in addr if c.isdigit()))
        col_int = column_index_from_string(col_str)
        _safe_write(ws, row_int, col_int, value_dict.get(path, ""))


def _fill_type_rows(
    ws,
    fields: List[Tuple[str, str]],
    value_dict: Dict[str, str],
) -> None:
    """Write dynamic fields into rows 28+ (two fields per row).

    Confirmed template column layout (universal_template.xlsx):
      C (3): left field label    E (5): left field value
      I (9): right field label   J (10): right field value
      G (7) is the right-side SECTION HEADER — never overwritten.

    Clears pre-existing PG labels/values in rows 28-57 first so stale data
    from the template doesn't bleed through for other instrument types.
    Inserts rows before _NOTES_START_ROW when the list overflows 30 rows.
    """
    # Clear label + value columns in the instrument body section.
    for r in range(_DYNAMIC_START_ROW, _NOTES_START_ROW):
        for col in (3, 5, 9, 10):
            _safe_write(ws, r, col, "")

    row = _DYNAMIC_START_ROW
    for i, (label, path) in enumerate(fields):
        if row >= _NOTES_START_ROW:
            ws.insert_rows(row)

        value = value_dict.get(path, "")
        if i % 2 == 0:   # left:  label → C (3), value → E (5)
            _safe_write(ws, row, 3, label)
            _safe_write(ws, row, 5, value)
        else:              # right: label → I (9), value → J (10)
            _safe_write(ws, row, 9, label)
            _safe_write(ws, row, 10, value)
            row += 1

    if fields and len(fields) % 2 == 1:
        row += 1   # noqa: F841


def _set_fitpage(ws) -> None:
    ws.page_setup.paperSize   = 9   # A4
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth  = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(
        left=0.5, right=0.5, top=0.75, bottom=0.75, header=0.3, footer=0.3,
    )
    max_row = ws.max_row or 74
    ws.print_area = f"A1:J{max_row}"


def _copy_sheet(src_ws, dest_wb: Workbook, new_title: str):
    """Copy src_ws into dest_wb as a new sheet named new_title."""
    dest_ws = dest_wb.create_sheet(title=new_title)
    for col_letter, col_dim in src_ws.column_dimensions.items():
        dest_ws.column_dimensions[col_letter].width = col_dim.width
    for row_idx, row_dim in src_ws.row_dimensions.items():
        dest_ws.row_dimensions[row_idx].height = row_dim.height
    for row in src_ws.iter_rows():
        for src_cell in row:
            if isinstance(src_cell, MergedCell):
                continue
            dest_cell = dest_ws.cell(row=src_cell.row, column=src_cell.column)
            dest_cell.value = src_cell.value
            if src_cell.has_style:
                dest_cell.font          = copy(src_cell.font)
                dest_cell.fill          = copy(src_cell.fill)
                dest_cell.border        = copy(src_cell.border)
                dest_cell.alignment     = copy(src_cell.alignment)
                dest_cell.number_format = src_cell.number_format
    for merged in src_ws.merged_cells.ranges:
        dest_ws.merge_cells(str(merged))
    return dest_ws


# ── Generator ─────────────────────────────────────────────────────────────────

class DatasheetXLSXGenerator(Generator):
    """One XLSX with one sheet per instrument/valve entity.

    Each sheet clones the first sheet of universal_template.xlsx, then:
      - Common-section cells (rows 2–27) are filled from the static cell map.
      - Type-specific fields (rows 28+) are written dynamically from ids_schema,
        matching the field list shown in the Bulk Review right-side panel.

    Field values are batch-resolved once per entity (no per-cell resolver calls).
    Duplicate paths are impossible: the common-path exclusion set and the
    deduplication set in _type_fields() guarantee each path appears at most once.
    """

    deliverable_type: ClassVar[str] = "datasheet"
    file_format: ClassVar[str] = "xlsx"

    def generate(self, canonical: JobCanonical, _template: TemplateConfig, active_sheet: Optional[str] = None) -> bytes:
        entities = [
            e for e in canonical.entities
            if e.entity_class in ("instrument", "valve")
        ]
        entities.sort(key=lambda e: e.tag or "")

        wb_out = Workbook()
        if wb_out.active:
            wb_out.remove(wb_out.active)

        if not entities:
            ws = wb_out.create_sheet(title="No Data")
            ws["A1"] = "No instrument or valve entities found in this job."
            out = io.BytesIO()
            wb_out.save(out)
            return out.getvalue()

        if not _TEMPLATE_PATH.exists():
            log.error("universal_template.xlsx not found at %s", _TEMPLATE_PATH)
            ws = wb_out.create_sheet(title="Error")
            ws["A1"] = f"Template file missing: {_TEMPLATE_PATH}"
            out = io.BytesIO()
            wb_out.save(out)
            return out.getvalue()

        # Load the template once — only the first sheet is used as the layout.
        wb_tpl = load_workbook(_TEMPLATE_PATH)
        template_ws = wb_tpl.worksheets[0]

        for entity in entities:
            sheet_name = _safe_name(entity.tag or str(entity.entity_id))
            dest_ws = _copy_sheet(template_ws, wb_out, sheet_name)

            # Auto-fetch vendor datasheet if entity doesn't already have vendor data.
            # This ensures exports include all vendor-populated fields without manual selection.
            if entity.entity_class in ("instrument", "valve") and not entity.vendor_match:
                from webapp.deliverables.vendor_match_client import fetch_vendor_datasheet
                import uuid
                tag = entity.tag or ""
                # Extract instrument code (e.g., "PIT" from "PIT-6064")
                inst_code = "".join(c for c in tag if c.isalpha()).upper()
                if inst_code and len(inst_code) <= 4:
                    vendor_data = fetch_vendor_datasheet(inst_code)
                    if vendor_data:
                        # Merge ids_* fields into entity.fields — only fill empty fields
                        # so user-saved overrides are never clobbered by vendor defaults.
                        for k, v in vendor_data.items():
                            if k.startswith("ids_") and v and not entity.fields.get(k):
                                entity.fields[k] = v
                        # Build vendor_match if we have identity fields
                        if vendor_data.get("_vendor_name") or vendor_data.get("_model_number"):
                            from webapp.deliverables.canonical import VendorMatch
                            catalog = {k: v for k, v in vendor_data.items()
                                      if not k.startswith("_") and not k.startswith("ids_") and v}
                            entity.vendor_match = VendorMatch(
                                vendor_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, str(entity.entity_id))),
                                vendor_name=vendor_data.get("_vendor_name", ""),
                                product_name=vendor_data.get("_model_number", ""),
                                part_number=vendor_data.get("_product_id", ""),
                                catalog_fields=catalog,
                            )

            # Batch-resolve all field values in one pass.
            value_dict = _entity_to_value_dict(entity)

            # Fill common-section cells (rows 2–27) — static map.
            _fill_common(dest_ws, value_dict)

            # Fill dynamic fields (rows 28+) — ALL panel fields not in fixed cells.
            dyn_fields = _all_dynamic_fields(entity, value_dict)
            _fill_type_rows(dest_ws, dyn_fields, value_dict)

            _set_fitpage(dest_ws)

            # ── Validation: total exported == total panel (zero missing, zero dup) ──
            all_panel_paths = {
                f.path
                for s in get_ids_sections_for_type(entity.sub_class)
                for f in s.fields
            }
            extra_paths = {p for _, p in _VENDOR_EXTRAS}
            exported_paths = set(_COMMON_PATHS & all_panel_paths) | {p for _, p in dyn_fields} | extra_paths
            missing = all_panel_paths - exported_paths
            dups    = len(dyn_fields) - len({p for _, p in dyn_fields})
            log.info(
                "Datasheet %s (%s): fixed_cells=%d  dynamic_fields=%d  "
                "panel_total=%d  missing=%d  duplicates=%d",
                entity.tag, entity.sub_class,
                len(_COMMON_CELL_MAP), len(dyn_fields),
                len(all_panel_paths), len(missing), dups,
            )
            if missing:
                log.warning("Fields in panel but not exported for %s: %s", entity.tag, sorted(missing))
            if dups:
                log.warning("Duplicate paths in dynamic list for %s: %d dups", entity.tag, dups)

        if active_sheet:
            safe = _safe_name(active_sheet)
            if safe in wb_out.sheetnames:
                wb_out.active = wb_out[safe]

        out = io.BytesIO()
        wb_out.save(out)
        return out.getvalue()


# Backwards-compatible alias.
ProfessionalDatasheetXLSXGenerator = DatasheetXLSXGenerator

REGISTRY.register(DatasheetXLSXGenerator)
