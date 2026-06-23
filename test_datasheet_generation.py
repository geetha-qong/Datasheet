#!/usr/bin/env python3
"""
Test script to generate a sample datasheet XLSX without needing a live database.
This demonstrates the complete datasheet generation flow with sample data.
"""

import sys
from uuid import uuid4
from pathlib import Path

# Add the webapp directory to the Python path
sys.path.insert(0, str(Path(__file__).parent / "webapp"))

from webapp.deliverables.canonical import CanonicalEntity, JobCanonical, VendorMatch
from webapp.deliverables.datasheet import ProfessionalDatasheetXLSXGenerator
from webapp.deliverables.template import TemplateConfig, DeliverableConfig


def create_sample_data():
    """Create sample canonical data for testing."""

    # Sample Pressure Transmitter (PT)
    pt_entity = CanonicalEntity(
        entity_id=uuid4(),
        entity_class="instrument",
        sub_class="PRESSURE TRANSMITTER",  # Will be normalized to "PT"
        tag="PIT-101",
        pid_number="P-001",
        sheet_number=1,
        bbox=(100, 200, 150, 250),
        fields={
            "service_description": "Main Supply Pressure",
            "line_no": "10",
            "ids_sil_level_required": "SIL 1",
            "ids_nace_applicable": "No",
            "ids_inlet_line_size": "1/2\"",
            "ids_inlet_line_material": "Stainless Steel",
            "ids_inlet_line_class": "Class 150",
            "ids_outlet_line_size": "1/2\"",
            "ids_outlet_line_material": "Stainless Steel",
            "ids_outlet_line_class": "Class 150",
            "ids_fluid": "Liquid Hydrocarbon",
            "ids_phase": "Liquid",
            "ids_required_cv": "2.5",
            "ids_selected_cv": "2.5",
            "ids_design_pressure_max": "1500",
            "ids_design_pressure_unit": "psi",
            "ids_design_temperature_max": "200",
            "ids_design_temperature_unit": "°F",
            "ids_position_transmitter_tag": "None",
            "ids_air_volume_tank": "No",
        },
        vendor_match=VendorMatch(
            vendor_id=uuid4(),
            vendor_name="Honeywell",
            product_name="ST100C",
            part_number="HN-ST100C-001",
            catalog_fields={
                "ids_body_type": "Inline",
                "body_material": "316L Stainless Steel",
                "ids_actuator_type": "Pneumatic",
                "ids_actuator_supply": "40-80 psi",
                "ids_input_signal": "4-20 mA",
                "ids_electrical_connection": "M20 Connector",
                "ids_enclosure_protection": "IP67",
                "ids_handwheel": "Optional",
                "ids_solenoid_valve": "None",
            }
        )
    )

    # Sample Temperature Transmitter (TT)
    tt_entity = CanonicalEntity(
        entity_id=uuid4(),
        entity_class="instrument",
        sub_class="TEMPERATURE TRANSMITTER",  # Will be normalized to "TT"
        tag="TIT-202",
        pid_number="P-001",
        sheet_number=1,
        bbox=(300, 200, 350, 250),
        fields={
            "service_description": "Reactor Outlet Temperature",
            "line_no": "20",
            "ids_sil_level_required": "SIL 2",
            "ids_nace_applicable": "Yes",
            "ids_inlet_line_size": "3/4\"",
            "ids_inlet_line_material": "Carbon Steel",
            "ids_inlet_line_class": "Class 300",
            "ids_outlet_line_size": "3/4\"",
            "ids_outlet_line_material": "Carbon Steel",
            "ids_outlet_line_class": "Class 300",
            "ids_fluid": "Process Fluid",
            "ids_phase": "Liquid",
            "ids_required_cv": "3.0",
            "ids_selected_cv": "3.0",
            "ids_design_pressure_max": "2000",
            "ids_design_pressure_unit": "psi",
            "ids_design_temperature_max": "400",
            "ids_design_temperature_unit": "°F",
            "ids_position_transmitter_tag": "None",
            "ids_air_volume_tank": "No",
        },
        vendor_match=VendorMatch(
            vendor_id=uuid4(),
            vendor_name="Endress+Hauser",
            product_name="Omnigrad T TT100",
            part_number="EH-TT100-002",
            catalog_fields={
                "ids_body_type": "Pocket",
                "body_material": "Brass",
                "ids_actuator_type": "Electronic",
                "ids_actuator_supply": "24 VDC",
                "ids_input_signal": "4-20 mA",
                "ids_electrical_connection": "DIN 43650C",
                "ids_enclosure_protection": "IP67",
                "ids_handwheel": "None",
                "ids_solenoid_valve": "None",
            }
        )
    )

    # Sample Control Valve (CV)
    cv_entity = CanonicalEntity(
        entity_id=uuid4(),
        entity_class="valve",
        sub_class="CONTROL VALVE",  # Will be normalized to "CV"
        tag="CV-301",
        pid_number="P-001",
        sheet_number=1,
        bbox=(500, 200, 550, 250),
        fields={
            "service_description": "Recycle Flow Control",
            "line_no": "30",
            "ids_sil_level_required": "SIL 1",
            "ids_nace_applicable": "No",
            "ids_inlet_line_size": "2\"",
            "ids_inlet_line_material": "Ductile Iron",
            "ids_inlet_line_class": "Class 125",
            "ids_outlet_line_size": "2\"",
            "ids_outlet_line_material": "Ductile Iron",
            "ids_outlet_line_class": "Class 125",
            "ids_fluid": "Liquid",
            "ids_phase": "Liquid",
            "ids_required_cv": "15.0",
            "ids_selected_cv": "15.0",
            "ids_design_pressure_max": "250",
            "ids_design_pressure_unit": "psi",
            "ids_design_temperature_max": "150",
            "ids_design_temperature_unit": "°F",
            "ids_position_transmitter_tag": "PIT-101",
            "ids_air_volume_tank": "2 Gallon",
        },
        vendor_match=VendorMatch(
            vendor_id=uuid4(),
            vendor_name="Emerson",
            product_name="Fisherr 667C",
            part_number="EM-667C-003",
            catalog_fields={
                "ids_body_type": "Sliding Gate",
                "body_material": "Cast Ductile Iron",
                "ids_actuator_type": "Pneumatic Diaphragm",
                "ids_actuator_supply": "60-100 psi",
                "ids_input_signal": "3-15 psi",
                "ids_electrical_connection": "None",
                "ids_enclosure_protection": "N/A",
                "ids_handwheel": "Yes",
                "ids_solenoid_valve": "Optional",
            }
        )
    )

    # Create JobCanonical with sample entities
    canonical = JobCanonical(
        job_id=999,  # Test job ID
        canonical_schema_version="1.0.0",
        customer_template_slug="default",
        entities=[pt_entity, tt_entity, cv_entity]
    )

    return canonical


def create_template():
    """Create a simple template config."""
    return TemplateConfig(
        slug="default",
        customer_name="Test Customer",
        deliverables={
            "datasheet": DeliverableConfig(
                font="Calibri"
            )
        }
    )


def main():
    """Generate the test datasheet XLSX."""

    print("=" * 70)
    print("DATASHEET XLSX GENERATION TEST")
    print("=" * 70)

    # Create sample data
    print("\n1. Creating sample canonical data...")
    canonical = create_sample_data()
    print(f"   ✓ Created {len(canonical.entities)} entities:")
    for entity in canonical.entities:
        print(f"     - {entity.tag} ({entity.sub_class})")

    # Create template
    print("\n2. Creating template config...")
    template = create_template()
    print(f"   ✓ Template: {template.customer_name}")

    # Generate XLSX
    print("\n3. Generating XLSX (Professional Layout)...")
    generator = ProfessionalDatasheetXLSXGenerator()
    xlsx_bytes = generator.generate(canonical, template)
    print(f"   ✓ XLSX generated ({len(xlsx_bytes):,} bytes)")

    # Save to file
    output_path = Path("/home/geetha-s-m/Downloads/test_datasheet.xlsx")
    output_path.write_bytes(xlsx_bytes)
    print(f"\n4. Saved to: {output_path}")
    print(f"   ✓ File size: {output_path.stat().st_size:,} bytes")

    print("\n" + "=" * 70)
    print("SUCCESS! You can now download and inspect the XLSX file.")
    print("=" * 70)
    print("\nFile details:")
    print(f"  Location: {output_path}")
    print(f"  Sheets: 3 (one per entity)")
    print(f"  Format: XLSX (Excel)")
    print("\nSheet contents:")
    for i, entity in enumerate(canonical.entities, 1):
        print(f"  Sheet {i}: {entity.tag} ({entity.sub_class})")


if __name__ == "__main__":
    main()
