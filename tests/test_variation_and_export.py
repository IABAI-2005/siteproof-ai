import base64
import re
import zlib

from app.domain.enums import EvidenceStatus, InputModality, InstructionForm, ScopeLabel, UserRole
from app.domain.models import EvidenceItem, InstructionRecord, ScopeAssessment
from app.agents.variation_agent import VariationAgent
from app.export.variation_exporter import VariationExporter


def test_verbal_possibly_additional_case_gets_missing_written_warning_without_blocking():
    instruction = InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=20,
        boq_quantity=10, location="Zone A", requester="Ahmed", form=InstructionForm.VERBAL,
        field_confidences={field: 0.95 for field in ("work", "requested_quantity", "installed_quantity", "boq_quantity", "location", "requester")},
    )
    scope = ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
        rationale="Quantity exceeds the BOQ.", cited_boq_ids=["BOQ-1"],
    )
    evidence = [EvidenceItem(
        evidence_id="written_instruction", case_id="CASE-1", name="Written instruction",
        source="contract", status=EvidenceStatus.MISSING,
    )]

    draft = VariationAgent().generate("CASE-1", instruction, scope, evidence)

    assert draft is not None
    assert draft.created_by_role is UserRole.SYSTEM
    assert any("written instruction" in warning.lower() for warning in draft.warnings)
    assert draft.zero_boq_match_notice is False


def test_variation_agent_generates_six_section_non_contradictory_draft():
    instruction = InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=20,
        boq_quantity=10, location="Zone A", requester="Ahmed", form=InstructionForm.WRITTEN,
    )
    scope = ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
        rationale="Quantity exceeds the BOQ.", cited_clause_ids=["Clause-1.1"], cited_boq_ids=["BOQ-1"],
    )

    draft = VariationAgent().generate("CASE-1", instruction, scope, [])

    assert draft is not None
    for section in ("Header", "Instruction Summary", "Scope Justification", "Evidence Checklist", "Decision-Support Disclaimer", "Sign-off"):
        assert section in draft.body_markdown
    assert "20" in draft.body_markdown
    assert "Zone A" in draft.body_markdown
    assert "no legal interpretation" in draft.disclaimer.lower()


def test_variation_exporter_produces_versioned_markdown_and_reportlab_pdf():
    instruction = InstructionRecord(
        work="Install concrete kerb", requested_quantity=20, installed_quantity=20,
        boq_quantity=10, location="Zone A", requester="Ahmed", form=InstructionForm.WRITTEN,
    )
    scope = ScopeAssessment(
        scope_label=ScopeLabel.POSSIBLY_ADDITIONAL, confidence=0.9,
        rationale="Quantity exceeds the BOQ.", cited_boq_ids=["BOQ-1"],
    )
    draft = VariationAgent().generate("CASE-1", instruction, scope, [])

    exporter = VariationExporter()
    markdown = exporter.to_markdown(draft)
    pdf = exporter.to_pdf(draft)

    expected_content = (
        "# Header",
        "## Instruction Summary",
        "## Scope Justification",
        "## Evidence Checklist",
        "## Decision-Support Disclaimer",
        "## Sign-off",
        "Decision support only: no legal interpretation and no monetary approval.",
        "QS: ____________________",
        "PM: ____________________",
    )
    for content in expected_content:
        assert content in markdown

    assert pdf.startswith(b"%PDF-")
    page_stream = re.search(rb"stream(.*?)endstream", pdf, re.DOTALL)
    assert page_stream is not None
    encoded_stream = page_stream.group(1).strip(b"\r\n")
    pdf_content = zlib.decompress(base64.a85decode(encoded_stream, adobe=True))
    rendered_lines = (line.lstrip("# ") for line in markdown.splitlines() if line.strip())
    for line in rendered_lines:
        assert line.encode() in pdf_content
