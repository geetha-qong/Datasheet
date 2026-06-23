"""
Professional Instrument Datasheet XLSX Generator.

Loads pg_template.xlsx (exact replica of 62-PG-151002_final.xlsx) and
populates only the live-data cells, leaving all styling/merges intact.
"""

import io
from pathlib import Path
from typing import ClassVar

from openpyxl import load_workbook

from webapp.deliverables.base import Generator
from webapp.deliverables.canonical import CanonicalEntity, JobCanonical
from webapp.deliverables.field_resolver import resolve_field
from webapp.deliverables.registry import REGISTRY
from webapp.deliverables.template import TemplateConfig

TEMPLATE_PATH = Path(__file__).parent / "pg_template.xlsx"

# Maps cell address -> (primary_field_path, fallback_field_path_or_None)
# Cells that carry only static text (labels, section headers) are NOT listed here.
CELL_MAP = {
    # ── GENERAL ──────────────────────────────────────────────────────────────
    "F2":  ("tag",                           None),
    "F3":  ("fields.service_description",    None),
    "E4":  ("pid_number",                    None),
    "J4":  ("fields.location",               None),
    "E5":  ("fields.ids_haz_area_class",     None),
    "J5":  ("fields.ids_ignition_temp",      None),
    "F6":  ("fields.ids_ambient_temp_min",   None),
    "H6":  ("fields.ids_ambient_temp_max",   None),
    "E7":  ("fields.equipment_no",           None),
    "J7":  ("fields.equipment_system",       None),

    # ── CERTIFICATION ─────────────────────────────────────────────────────────
    "E8":  ("fields.ids_nace_applicable",    None),
    "J8":  ("fields.ids_ibr_requirement",    None),
    "E9":  ("fields.ids_certification_type", None),
    "J9":  ("fields.ids_special_requirement",None),

    # ── PIPE LINE ─────────────────────────────────────────────────────────────
    "F10": ("fields.line_no",                None),
    "F11": ("fields.ids_inlet_line_size",    None),
    "F12": ("fields.piping_class",           None),

    # ── PROCESS CONDITIONS ────────────────────────────────────────────────────
    "F13": ("fields.ids_case",               None),
    "F14": ("fields.ids_fluid",              None),
    "F15": ("fields.ids_corrosive",          None),
    "F16": ("fields.ids_solidifying",        None),

    # Design conditions (row 18-19 value cols)
    "E18": ("fields.ids_design_pressure_min",  None),
    "F18": ("fields.ids_design_pressure_nor",  None),
    "G18": ("fields.ids_design_pressure_max",  None),
    "D18": ("fields.ids_design_pressure_unit", None),
    "E19": ("fields.ids_design_temperature_min",  None),
    "F19": ("fields.ids_design_temperature_nor",  None),
    "G19": ("fields.ids_design_temperature_max",  None),
    "D19": ("fields.ids_design_temperature_unit", None),

    # Operating conditions (row 21-22)
    "E21": ("fields.ids_op_pressure_min",    None),
    "F21": ("fields.ids_op_pressure_nor",    None),
    "G21": ("fields.ids_op_pressure_max",    None),
    "D21": ("fields.ids_op_pressure_unit",   None),
    "E22": ("fields.ids_op_temperature_min", None),
    "F22": ("fields.ids_op_temperature_nor", None),
    "G22": ("fields.ids_op_temperature_max", None),
    "D22": ("fields.ids_op_temperature_unit",None),

    # Viscosity / Density (row 23)
    "E23": ("fields.ids_viscosity",          None),
    "F23": ("fields.ids_density",            None),

    # ── RANGE ─────────────────────────────────────────────────────────────────
    "F25": ("fields.ids_instrument_range_min",  None),
    "G25": ("fields.ids_instrument_range_max",  None),
    "E25": ("fields.ids_instrument_range_unit", None),
    "F26": ("fields.ids_calb_range_min",        None),
    "G26": ("fields.ids_calb_range_max",        None),
    "E26": ("fields.ids_calb_range_unit",       None),
    "F27": ("fields.ids_display_range_min",     None),
    "G27": ("fields.ids_display_range_max",     None),
    "E27": ("fields.ids_display_range_unit",    None),

    # ── GAUGE BODY (left panel rows 28-39) ───────────────────────────────────
    "E28": ("fields.ids_case_type",              None),
    "E29": ("fields.ids_case_material",          "vendor_match.catalog_fields.body_material"),
    "E30": ("fields.ids_nominal_size",           None),
    "E31": ("fields.ids_window_material",        None),
    "E32": ("fields.ids_ring_material",          None),
    "E33": ("fields.ids_scale_range",            None),
    "E34": ("fields.ids_bourdon_tube_material",  None),
    "E35": ("fields.ids_socket_material",        None),
    "E36": ("fields.ids_movement_material",      None),
    "E37": ("fields.ids_connection_size",        None),
    "E38": ("fields.ids_connection_type",        None),
    "E39": ("fields.ids_connection_position",    None),

    # Right panel rows 28-39 (GAUGE CONSTRUCTION CONT.)
    "I28": ("fields.ids_fill_liquid",            None),
    "I29": ("fields.ids_ip_rating",              None),
    "I30": ("fields.ids_safety_pattern",         None),
    "I31": ("fields.ids_blowout_disk",           None),
    "I32": ("fields.ids_process_connector",      None),
    "I33": ("fields.ids_syphon",                 None),
    "I34": ("fields.ids_snubber",                None),
    "I35": ("fields.ids_pulsation_dampener",     None),
    "I36": ("fields.ids_diaphragm_seal",         None),
    "I37": ("fields.ids_diaphragm_material",     None),
    "I38": ("fields.ids_capillary_length",       None),
    "I39": ("fields.ids_remote_seal",            None),

    # ── SENSING ELEMENT (rows 40-43) ─────────────────────────────────────────
    "E40": ("fields.ids_element_type",           None),
    "E41": ("fields.ids_element_material",       None),
    "E42": ("fields.ids_element_rating",         None),
    "E43": ("fields.ids_element_connection",     None),

    # Right panel rows 40-43
    "I40": ("fields.ids_thermowell_type",        None),
    "I41": ("fields.ids_thermowell_material",    None),
    "I42": ("fields.ids_insertion_length",       None),
    "I43": ("fields.ids_stem_length",            None),

    # ── DIAL / DISPLAY (rows 44-53) ──────────────────────────────────────────
    "E44": ("fields.ids_dial_size",              None),
    "E45": ("fields.ids_dial_material",          None),
    "E46": ("fields.ids_pointer_material",       None),
    "E47": ("fields.ids_dial_color",             None),
    "E48": ("fields.ids_scale_units",            None),
    "E49": ("fields.ids_dual_scale",             None),
    "E50": ("fields.ids_set_point",              None),

    # Right panel rows 44-50 (ADDITIONAL SPECS)
    "I44": ("fields.ids_electrical_output",      None),
    "I45": ("fields.ids_output_signal",          None),
    "I46": ("fields.ids_power_supply",           None),
    "I47": ("fields.ids_electrical_connection",  "vendor_match.catalog_fields.ids_electrical_connection"),
    "I48": ("fields.ids_enclosure_protection",   "vendor_match.catalog_fields.ids_enclosure_protection"),
    "I49": ("fields.ids_hazardous_area",         None),
    "I50": ("fields.ids_approvals",              None),

    # Right panel rows 51-53 (PERFORMANCE)
    "I51": ("fields.ids_accuracy",               None),
    "I52": ("fields.ids_repeatability",          None),
    "I53": ("fields.ids_response_time",          None),

    # ── PURCHASE (rows 54-57) ─────────────────────────────────────────────────
    "E54": ("vendor_match.vendor_name",          None),
    "E55": ("vendor_match.product_name",         None),
    "E56": ("vendor_match.part_number",          None),
    "E57": ("fields.ids_po_number",              None),
}


def _val(entity: CanonicalEntity, primary: str, fallback=None) -> str:
    """Resolve a field value, trying fallback if primary is empty."""
    v = resolve_field(entity, primary)
    if not v and fallback:
        v = resolve_field(entity, fallback)
    return v if v else "-"


class ProfessionalDatasheetXLSXGenerator(Generator):
    """Generates datasheets by populating the pg_template.xlsx base file."""

    deliverable_type: ClassVar[str] = "datasheet"
    file_format: ClassVar[str] = "xlsx"

    def generate(self, canonical: JobCanonical, template: TemplateConfig) -> bytes:
        entities = [e for e in canonical.entities if e.entity_class in ("instrument", "valve")]

        wb_out = None

        for entity in entities:
            # Load a fresh copy of the template for each sheet
            wb_tpl = load_workbook(TEMPLATE_PATH)
            ws = wb_tpl.active

            # Keep template layout empty — no data population
            sheet_name = _safe_name(entity.tag or str(entity.entity_id))

            if wb_out is None:
                # First entity: rename the active sheet
                wb_out = wb_tpl
                ws.title = sheet_name
            else:
                # Subsequent entities: copy the sheet into the accumulator workbook
                from openpyxl import Workbook
                # openpyxl has no native copy-sheet-across-workbooks;
                # save to bytes and re-open to grab the sheet
                buf = io.BytesIO()
                wb_tpl.save(buf)
                buf.seek(0)
                wb_tmp = load_workbook(buf)
                ws_tmp = wb_tmp.active
                ws_tmp.title = sheet_name
                # Append sheet by copying into wb_out
                wb_out.move_sheet  # just a check it exists
                _copy_sheet(wb_tmp.active, wb_out, sheet_name)

        if wb_out is None:
            # No entities — return a blank template
            wb_out = load_workbook(TEMPLATE_PATH)

        out = io.BytesIO()
        wb_out.save(out)
        return out.getvalue()


def _safe_name(name: str) -> str:
    safe = "".join(c if c not in "[]:*?/\\" else "_" for c in name)
    return safe[:31]


def _copy_sheet(src_ws, dest_wb, new_title: str):
    """Copy a worksheet from one workbook into another using openpyxl internals."""
    from copy import copy
    from openpyxl.utils import get_column_letter

    dest_ws = dest_wb.create_sheet(title=new_title)

    # Copy column dimensions
    for col_letter, col_dim in src_ws.column_dimensions.items():
        dest_ws.column_dimensions[col_letter].width = col_dim.width

    # Copy row dimensions
    for row_idx, row_dim in src_ws.row_dimensions.items():
        dest_ws.row_dimensions[row_idx].height = row_dim.height

    # Copy cell values and styles
    for row in src_ws.iter_rows():
        for src_cell in row:
            from openpyxl.cell.cell import MergedCell
            if isinstance(src_cell, MergedCell):
                continue
            dest_cell = dest_ws.cell(row=src_cell.row, column=src_cell.column)
            dest_cell.value = src_cell.value
            if src_cell.has_style:
                dest_cell.font = copy(src_cell.font)
                dest_cell.fill = copy(src_cell.fill)
                dest_cell.border = copy(src_cell.border)
                dest_cell.alignment = copy(src_cell.alignment)
                dest_cell.number_format = src_cell.number_format

    # Copy merged cells
    for merged in src_ws.merged_cells.ranges:
        dest_ws.merge_cells(str(merged))

    # Copy page setup
    dest_ws.page_setup.paperSize = src_ws.page_setup.paperSize
    dest_ws.page_setup.orientation = src_ws.page_setup.orientation
    dest_ws.page_setup.fitToHeight = src_ws.page_setup.fitToHeight
    dest_ws.page_setup.fitToWidth = src_ws.page_setup.fitToWidth
    dest_ws.sheet_properties.pageSetUpPr.fitToPage = True


REGISTRY.register(ProfessionalDatasheetXLSXGenerator)
