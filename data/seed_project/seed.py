"""Create the deterministic synthetic residential building project for demos and evaluation."""

import json
from pathlib import Path


def build_seed_payload() -> tuple[dict, list[dict], list[dict]]:
    project_id = "seed-project-01"
    project = {
        "project_id": project_id,
        "name": "New Cairo Residential Building — Block B",
        "description": (
            "6-storey reinforced-concrete residential building (Basement, Ground + 5 typical floors, "
            "and Roof) in New Cairo covering structural, masonry, architectural finishes, MEP, and external works."
        ),
        "is_seed": True,
    }

    clauses = [
        {
            "clause_id": "Clause-1.1",
            "project_id": project_id,
            "title": "General Scope of Works",
            "text": (
                "The Contractor shall execute and complete all structural concrete, masonry blockwork, "
                "plastering, waterproofing, architectural finishes, electrical, plumbing, HVAC, fire protection, "
                "and external site works for New Cairo Residential Building Block B (Basement, Ground, 5 Typical "
                "Floors, and Roof) in accordance with the Contract Drawings, Technical Specifications, and BOQ."
            ),
            "page_num": 1,
            "required_evidence_hints": [],
        },
        {
            "clause_id": "Clause-2.1",
            "project_id": project_id,
            "title": "Substructure and Structural Concrete Works",
            "text": (
                "Excavation, C15 blinding, and Grade C35 reinforced concrete for the raft foundation, retaining "
                "walls, columns, beams, and suspended slabs shall be executed with Grade B500B deformed steel "
                "reinforcement. Concrete cube test and steel reinforcement inspection records are mandatory "
                "prior to every pour and for any additional structural concrete claim."
            ),
            "page_num": 2,
            "required_evidence_hints": ["inspection_record"],
        },
        {
            "clause_id": "Clause-3.1",
            "project_id": project_id,
            "title": "Masonry and Internal Partition Blockwork",
            "text": (
                "External perimeter walls shall be built with 250 mm hollow cement blocks and internal apartment "
                "partitions with 120 mm cement blocks laid in 1:4 cement-sand mortar, complete with galvanized "
                "wall ties and reinforced precast lintels over all door and window openings."
            ),
            "page_num": 3,
            "required_evidence_hints": [],
        },
        {
            "clause_id": "Clause-4.1",
            "project_id": project_id,
            "title": "Internal and External Cement-Sand Plastering",
            "text": (
                "All internal masonry walls and concrete soffits shall receive a spatter dash coat followed by "
                "20 mm cement-sand plaster finished plumb and true. External facades shall receive 20 mm plaster "
                "with corner beads. Any plastering quantity exceeding BOQ allowances requires a joint measurement "
                "sheet signed on site."
            ),
            "page_num": 4,
            "required_evidence_hints": ["measurement_sheet"],
        },
        {
            "clause_id": "Clause-5.1",
            "project_id": project_id,
            "title": "Roof Waterproofing and Thermal Insulation",
            "text": (
                "The main roof slab (420 m2) shall be waterproofed with two cross-laid layers of 4 mm APP-modified "
                "bituminous torch-on membrane over primer, topped with 50 mm extruded polystyrene (XPS) rigid "
                "thermal insulation boards, separation fleece, and sloped protective screed. Wet areas shall "
                "receive two coats of cementitious waterproofing. Flood-test inspection records and site photos "
                "are required before screed placement."
            ),
            "page_num": 5,
            "required_evidence_hints": ["inspection_record", "photo"],
        },
        {
            "clause_id": "Clause-6.1",
            "project_id": project_id,
            "title": "Porcelain and Ceramic Floor and Wall Tiling",
            "text": (
                "All apartment living rooms, bedrooms, and internal corridors across Floors 1 to 5 shall be paved "
                "with 600x600 mm matte porcelain flooring laid over cement-sand mortar bed, with a Contract "
                "Drawing floor tiling scope of 1,450 m2. Bathrooms and kitchens shall receive 300x600 mm glazed "
                "ceramic wall tiles. Any area adjustment requires a joint site measurement sheet."
            ),
            "page_num": 6,
            "required_evidence_hints": ["measurement_sheet"],
        },
        {
            "clause_id": "Clause-7.1",
            "project_id": project_id,
            "title": "Internal Emulsion and External Textured Painting",
            "text": (
                "All plastered internal walls and ceilings shall receive one coat of alkali-resistant primer, "
                "two putty skim coats, and two finish coats of washable matte acrylic emulsion paint. External "
                "plastered facades shall receive acrylic textured exterior coating over primer."
            ),
            "page_num": 7,
            "required_evidence_hints": [],
        },
        {
            "clause_id": "Clause-8.1",
            "project_id": project_id,
            "title": "Aluminum Windows and Balcony Sliding Doors",
            "text": (
                "All exterior apartment windows and balcony sliding doors (280 m2 total opening area) shall use "
                "thermally broken powder-coated aluminum profiles glazed with 24 mm double-glazed Low-E insulated "
                "glass units (6+12+6 mm) with EPDM weather seals to comply with residential energy-code standards. "
                "Material submittal and frame installation inspection records are required."
            ),
            "page_num": 8,
            "required_evidence_hints": ["inspection_record"],
        },
        {
            "clause_id": "Clause-9.1",
            "project_id": project_id,
            "title": "Apartment Entrance and Internal Timber Doors",
            "text": (
                "Each of the 10 apartments shall be fitted with one 60-minute fire-rated solid-core oak-veneered "
                "main entrance door with mortise lockset, closer, and optical viewer, together with flush HDF "
                "internal bedroom and bathroom doors complete with stainless steel ironmongery."
            ),
            "page_num": 9,
            "required_evidence_hints": [],
        },
        {
            "clause_id": "Clause-10.1",
            "project_id": project_id,
            "title": "Electrical Power Distribution, Sockets, and Lighting",
            "text": (
                "Electrical scope includes the basement 400A Main Distribution Board (MDB), 10 apartment 63A "
                "sub-distribution boards, concealed heavy-gauge PVC conduits, copper wiring, 18 twin 16A power "
                "sockets per apartment (180 points total), and 240 recessed LED luminaires. Concealed conduits "
                "and additional socket points must be documented with pre-plaster photos and an inspection record."
            ),
            "page_num": 10,
            "required_evidence_hints": ["photo", "inspection_record"],
        },
        {
            "clause_id": "Clause-11.1",
            "project_id": project_id,
            "title": "Plumbing, Potable Water Supply, and Drainage",
            "text": (
                "Potable water risers and apartment distribution lines shall be PN20 polypropylene (PPR) pipes "
                "hydrostatically tested to 10 bar for 2 hours. Soil and waste stacks shall be uPVC Class 5 pipes "
                "connected to ground inspection chambers. Sanitaryware packages shall be installed in all 20 wet "
                "rooms. Pressure-test inspection records are required before concealing pipework."
            ),
            "page_num": 11,
            "required_evidence_hints": ["inspection_record"],
        },
        {
            "clause_id": "Clause-12.1",
            "project_id": project_id,
            "title": "HVAC Split Pre-Piping and Rooftop Solar Water Heaters",
            "text": (
                "The Contractor shall install insulated copper refrigerant pre-piping, condensate drain lines, "
                "and outdoor brackets for 20 apartment AC locations. In addition, the Contract Technical Schedule "
                "includes supplying and installing 10 rooftop solar water heating collectors (200 L storage tank "
                "per apartment) integrated with the domestic hot water risers."
            ),
            "page_num": 12,
            "required_evidence_hints": [],
        },
        {
            "clause_id": "Clause-13.1",
            "project_id": project_id,
            "title": "Fire-Fighting Booster Pump Set and Fire Alarm",
            "text": (
                "The fire-protection installation shall include hose reel cabinets on each floor, addressable "
                "smoke detectors, and a complete UL/FM-listed basement fire-fighting booster pump assembly "
                "comprising one electric duty pump, one diesel standby pump, and one jockey pump with controller "
                "panel. Civil Defense commissioning inspection records are required."
            ),
            "page_num": 13,
            "required_evidence_hints": ["inspection_record"],
        },
        {
            "clause_id": "Clause-14.1",
            "project_id": project_id,
            "title": "Passenger Elevator Supply and Installation",
            "text": (
                "The Contract Scope includes furnishing, installing, testing, and commissioning one 8-passenger "
                "(630 kg) machine-room-less (MRL) electric passenger elevator serving Basement, Ground, and Floors "
                "1 to 5, including stainless steel cabin finishes, landing doors, safety gear, and third-party "
                "load-test inspection record."
            ),
            "page_num": 14,
            "required_evidence_hints": ["inspection_record"],
        },
        {
            "clause_id": "Clause-15.1",
            "project_id": project_id,
            "title": "External Paving, Kerbstones, and Perimeter Boundary Wall",
            "text": (
                "External site works around Block B cover compacted sub-base, 60 mm interlocking concrete pavers "
                "for pedestrian walkways and parking bays, 150x300 mm precast concrete kerbstones on concrete "
                "haunching, and an 85 m plastered masonry perimeter boundary wall with steel vehicular gate. "
                "Extra external areas must be confirmed via a joint measurement sheet."
            ),
            "page_num": 15,
            "required_evidence_hints": ["measurement_sheet"],
        },
        {
            "clause_id": "Clause-16.1",
            "project_id": project_id,
            "title": "Underground Storm-Water Retention Tank",
            "text": (
                "Under the civil drainage specification, the Contractor shall excavate, cast, waterproof, and "
                "connect a 25 m3 reinforced concrete underground storm-water retention tank with dual submersible "
                "pumps beneath the front courtyard, verified by a joint measurement sheet and waterproofing "
                "inspection record."
            ),
            "page_num": 16,
            "required_evidence_hints": ["measurement_sheet", "inspection_record"],
        },
        {
            "clause_id": "Clause-17.1",
            "project_id": project_id,
            "title": "Procedural Rule: Photographic Evidence and Site Diary",
            "text": (
                "Procedural requirement only (does not alter contracted scope or BOQ quantities): before closing "
                "any concealed work or submitting a variation notification, the Site Engineer shall attach dated "
                "site photographs showing the location and progress of work."
            ),
            "page_num": 17,
            "required_evidence_hints": ["photo"],
        },
        {
            "clause_id": "Clause-18.1",
            "project_id": project_id,
            "title": "Procedural Rule: Joint Measurement and Concealed Inspection",
            "text": (
                "Procedural requirement only (not a scope or quantity conflict): every re-measurable addition, "
                "excavation overrun, or concealed MEP addition must be accompanied by a signed joint measurement "
                "sheet and consultant inspection record before commercial assessment."
            ),
            "page_num": 18,
            "required_evidence_hints": ["measurement_sheet", "inspection_record"],
        },
        {
            "clause_id": "Clause-19.1",
            "project_id": project_id,
            "title": "Procedural Rule: Variation Valuation and Review",
            "text": (
                "Procedural requirement only (not a scope conflict): verified additions beyond the BOQ shall be "
                "assessed using analogous BOQ unit rates or substantiated daywork measurement sheets. Quantity "
                "Surveyor review and Project Manager approval are required before any variation request is issued "
                "to the Client."
            ),
            "page_num": 19,
            "required_evidence_hints": ["measurement_sheet"],
        },
        {
            "clause_id": "Clause-20.1",
            "project_id": project_id,
            "title": "Procedural Rule: Written Variation Notice",
            "text": (
                "Procedural requirement only (does not conflict with BOQ scope): any instruction from the Client "
                "or Consultant that may constitute extra work requires a written variation notice within 7 "
                "calendar days. A verbal instruction missing written confirmation is flagged with a warning so "
                "the drafted variation request can be used to obtain formal written confirmation."
            ),
            "page_num": 20,
            "required_evidence_hints": ["written_instruction"],
        },
    ]

    boq = [
        {
            "item_code": "BOQ-01",
            "project_id": project_id,
            "description": "Bulk excavation in sandy soil for basement and raft foundation",
            "unit": "m3",
            "quantity": 950.0,
            "unit_rate": 180.0,
            "section": "Substructure",
        },
        {
            "item_code": "BOQ-02",
            "project_id": project_id,
            "description": "Plain concrete blinding Grade C15 (100 mm thick) under raft foundation",
            "unit": "m3",
            "quantity": 45.0,
            "unit_rate": 2600.0,
            "section": "Substructure",
        },
        {
            "item_code": "BOQ-03",
            "project_id": project_id,
            "description": "Reinforced concrete Grade C35 for raft foundation and basement retaining walls",
            "unit": "m3",
            "quantity": 320.0,
            "unit_rate": 4800.0,
            "section": "Substructure",
        },
        {
            "item_code": "BOQ-04",
            "project_id": project_id,
            "description": "Reinforced concrete Grade C35 for superstructure columns, beams, and flat slabs",
            "unit": "m3",
            "quantity": 680.0,
            "unit_rate": 5100.0,
            "section": "Superstructure",
        },
        {
            "item_code": "BOQ-05",
            "project_id": project_id,
            "description": "Deformed steel reinforcement Grade B500B supplied, cut, bent, and fixed",
            "unit": "ton",
            "quantity": 115.0,
            "unit_rate": 42000.0,
            "section": "Superstructure",
        },
        {
            "item_code": "BOQ-06",
            "project_id": project_id,
            "description": "250 mm hollow cement blockwork for external perimeter walls in 1:4 mortar",
            "unit": "m2",
            "quantity": 1650.0,
            "unit_rate": 420.0,
            "section": "Masonry",
        },
        {
            "item_code": "BOQ-07",
            "project_id": project_id,
            "description": "120 mm cement blockwork for internal apartment partitions with wall ties and lintels",
            "unit": "m2",
            "quantity": 2100.0,
            "unit_rate": 290.0,
            "section": "Masonry",
        },
        {
            "item_code": "BOQ-08",
            "project_id": project_id,
            "description": "Internal 20 mm cement-sand plastering on walls and soffits with spatter dash",
            "unit": "m2",
            "quantity": 5400.0,
            "unit_rate": 165.0,
            "section": "Finishes",
        },
        {
            "item_code": "BOQ-09",
            "project_id": project_id,
            "description": "External 20 mm cement-sand facade plastering with galvanized corner beads",
            "unit": "m2",
            "quantity": 1750.0,
            "unit_rate": 195.0,
            "section": "Finishes",
        },
        {
            "item_code": "BOQ-10",
            "project_id": project_id,
            "description": "Roof waterproofing — single layer 3 mm bituminous membrane with screed (no XPS insulation)",
            "unit": "m2",
            "quantity": 420.0,
            "unit_rate": 310.0,
            "section": "Waterproofing",
        },
        {
            "item_code": "BOQ-11",
            "project_id": project_id,
            "description": "Cementitious brush-applied wet-area waterproofing for bathrooms and kitchens (2 coats)",
            "unit": "m2",
            "quantity": 380.0,
            "unit_rate": 260.0,
            "section": "Waterproofing",
        },
        {
            "item_code": "BOQ-12",
            "project_id": project_id,
            "description": "Matte 600x600 mm porcelain floor tiles for apartments and internal corridors",
            "unit": "m2",
            "quantity": 1150.0,
            "unit_rate": 720.0,
            "section": "Finishes",
        },
        {
            "item_code": "BOQ-13",
            "project_id": project_id,
            "description": "Glazed 300x600 mm ceramic wall tiles for bathrooms and kitchens with adhesive and grout",
            "unit": "m2",
            "quantity": 920.0,
            "unit_rate": 540.0,
            "section": "Finishes",
        },
        {
            "item_code": "BOQ-14",
            "project_id": project_id,
            "description": "Internal washable matte acrylic emulsion paint (primer, 2 putty coats, 2 finish coats)",
            "unit": "m2",
            "quantity": 5400.0,
            "unit_rate": 140.0,
            "section": "Finishes",
        },
        {
            "item_code": "BOQ-15",
            "project_id": project_id,
            "description": "Exterior acrylic textured facade paint over alkali-resistant primer",
            "unit": "m2",
            "quantity": 1750.0,
            "unit_rate": 210.0,
            "section": "Finishes",
        },
        {
            "item_code": "BOQ-16",
            "project_id": project_id,
            "description": "Aluminum windows and balcony doors — standard non-thermal frames, 6 mm single clear glass",
            "unit": "m2",
            "quantity": 280.0,
            "unit_rate": 3800.0,
            "section": "Doors & Windows",
        },
        {
            "item_code": "BOQ-17",
            "project_id": project_id,
            "description": "60-minute fire-rated solid-core oak-veneered apartment main entrance doors with lockset",
            "unit": "nr",
            "quantity": 10.0,
            "unit_rate": 14500.0,
            "section": "Doors & Windows",
        },
        {
            "item_code": "BOQ-18",
            "project_id": project_id,
            "description": "Internal flush HDF bedroom and bathroom doors complete with stainless steel hardware",
            "unit": "nr",
            "quantity": 50.0,
            "unit_rate": 6200.0,
            "section": "Doors & Windows",
        },
        {
            "item_code": "BOQ-19",
            "project_id": project_id,
            "description": "Basement 400A Main Distribution Board (MDB) and 10 apartment 63A sub-distribution boards",
            "unit": "nr",
            "quantity": 11.0,
            "unit_rate": 28000.0,
            "section": "Electrical",
        },
        {
            "item_code": "BOQ-20",
            "project_id": project_id,
            "description": "Concealed PVC conduits, copper wiring, and 16A twin power socket points",
            "unit": "nr",
            "quantity": 180.0,
            "unit_rate": 650.0,
            "section": "Electrical",
        },
        {
            "item_code": "BOQ-21",
            "project_id": project_id,
            "description": "Recessed 18W LED downlights and stairwell emergency lighting points with wiring",
            "unit": "nr",
            "quantity": 240.0,
            "unit_rate": 480.0,
            "section": "Electrical",
        },
        {
            "item_code": "BOQ-22",
            "project_id": project_id,
            "description": "PN20 PPR potable water supply piping, isolation valves, and roof header distribution",
            "unit": "m",
            "quantity": 640.0,
            "unit_rate": 240.0,
            "section": "Plumbing",
        },
        {
            "item_code": "BOQ-23",
            "project_id": project_id,
            "description": "uPVC Class 5 soil and waste drainage risers, floor traps, and inspection chambers",
            "unit": "m",
            "quantity": 480.0,
            "unit_rate": 310.0,
            "section": "Plumbing",
        },
        {
            "item_code": "BOQ-24",
            "project_id": project_id,
            "description": "Insulated copper refrigerant pre-piping, condensate drain, and brackets for split AC units",
            "unit": "nr",
            "quantity": 20.0,
            "unit_rate": 4200.0,
            "section": "HVAC",
        },
        {
            "item_code": "BOQ-25",
            "project_id": project_id,
            "description": "Apartment bathroom and kitchen sanitaryware package (WC, basin, shower mixer, sink)",
            "unit": "set",
            "quantity": 20.0,
            "unit_rate": 16500.0,
            "section": "Plumbing",
        },
        {
            "item_code": "BOQ-26",
            "project_id": project_id,
            "description": "Basement fire booster pump — single electric pump only (no diesel standby or jockey pump)",
            "unit": "nr",
            "quantity": 1.0,
            "unit_rate": 95000.0,
            "section": "Fire Protection",
        },
        {
            "item_code": "BOQ-27",
            "project_id": project_id,
            "description": "Fire hose reel cabinets (30 m hose) and addressable smoke detectors across all floors",
            "unit": "nr",
            "quantity": 36.0,
            "unit_rate": 5800.0,
            "section": "Fire Protection",
        },
        {
            "item_code": "BOQ-28",
            "project_id": project_id,
            "description": "60 mm interlocking concrete pavers on compacted sand bed for walkways and parking bays",
            "unit": "m2",
            "quantity": 340.0,
            "unit_rate": 360.0,
            "section": "External Works",
        },
        {
            "item_code": "BOQ-29",
            "project_id": project_id,
            "description": "Precast concrete kerbstones (150x300 mm) on concrete haunching along driveway",
            "unit": "m",
            "quantity": 120.0,
            "unit_rate": 290.0,
            "section": "External Works",
        },
        {
            "item_code": "BOQ-30",
            "project_id": project_id,
            "description": "2.2 m masonry perimeter boundary wall with plaster, paint, and steel vehicular gate",
            "unit": "m",
            "quantity": 85.0,
            "unit_rate": 2400.0,
            "section": "External Works",
        },
    ]

    return project, clauses, boq


def write_seed(output_dir: str | Path | None = None) -> Path:
    directory = Path(output_dir or Path(__file__).parent)
    directory.mkdir(parents=True, exist_ok=True)
    project, clauses, boq = build_seed_payload()
    (directory / "project.json").write_text(json.dumps(project, indent=2), encoding="utf-8")
    (directory / "contract_clauses.json").write_text(json.dumps(clauses, indent=2), encoding="utf-8")
    (directory / "boq_items.json").write_text(json.dumps(boq, indent=2), encoding="utf-8")
    return directory


if __name__ == "__main__":
    write_seed()
