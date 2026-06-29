"""I/O List deliverable generators (CSV + XLSX).

Shows all instruments (entity_class == "instrument") with their DCS/PLC
signal and wiring data. The io_type column (AI/AO/DI/DO) is empty for
locally-mounted instruments that have no control-system connection.
"""

import csv
import io as _io
from typing import ClassVar, List

from openpyxl import Workbook
from openpyxl.styles import Font

from webapp.deliverables.base import Generator
from webapp.deliverables.canonical import CanonicalEntity, JobCanonical
from webapp.deliverables.field_resolver import resolve_field
from webapp.deliverables.registry import REGISTRY
from webapp.deliverables.sort_utils import instrument_sort_key
from webapp.deliverables.template import DeliverableConfig, TemplateConfig


def _filter_instruments(entities: List[CanonicalEntity]) -> List[CanonicalEntity]:
    return [e for e in entities if e.entity_class == "instrument"]


def _ordered_columns(cfg: DeliverableConfig):
    return sorted(cfg.columns, key=lambda c: c.order)


class IOListCSVGenerator(Generator):
    deliverable_type: ClassVar[str] = "io_list"
    file_format: ClassVar[str] = "csv"

    def generate(self, canonical: JobCanonical, template: TemplateConfig) -> bytes:
        deliv = template.deliverables["io_list"]
        columns = _ordered_columns(deliv)
        instruments = _filter_instruments(canonical.entities)
        instruments.sort(key=lambda e: instrument_sort_key(e.tag or ""))
        buf = _io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([c.header for c in columns])
        for inst in instruments:
            writer.writerow([resolve_field(inst, c.field) for c in columns])
        return buf.getvalue().encode("utf-8")


class IOListXLSXGenerator(Generator):
    deliverable_type: ClassVar[str] = "io_list"
    file_format: ClassVar[str] = "xlsx"

    def generate(self, canonical: JobCanonical, template: TemplateConfig) -> bytes:
        deliv = template.deliverables["io_list"]
        columns = _ordered_columns(deliv)
        instruments = _filter_instruments(canonical.entities)
        instruments.sort(key=lambda e: instrument_sort_key(e.tag or ""))
        wb = Workbook()
        ws = wb.active
        raw_title = deliv.sheet_name or "IO List"
        ws.title = raw_title.replace("/", "-").replace("\\", "-")[:31]
        ws.append([c.header for c in columns])
        header_font = Font(name=deliv.font, bold=True)
        for cell in ws[1]:
            cell.font = header_font
        for inst in instruments:
            ws.append([resolve_field(inst, c.field) for c in columns])
        buf = _io.BytesIO()
        wb.save(buf)
        return buf.getvalue()


REGISTRY.register(IOListCSVGenerator)
REGISTRY.register(IOListXLSXGenerator)
