"""Deterministic variation draft generation and verbal-instruction reflexes."""

from app.domain.enums import EvidenceStatus, ScopeLabel, UserRole
from app.domain.models import EvidenceItem, InstructionRecord, ScopeAssessment, VariationDraft


class VariationAgent:
    DISCLAIMER = "Decision support only: no legal interpretation and no monetary approval."

    def generate(
        self,
        case_id: str,
        instruction: InstructionRecord,
        scope: ScopeAssessment,
        evidence: list[EvidenceItem],
    ) -> VariationDraft | None:
        if scope.scope_label is not ScopeLabel.POSSIBLY_ADDITIONAL:
            return None

        warnings = []
        if instruction.form.value == "verbal" and any(
            item.evidence_id == "written_instruction" and item.status is EvidenceStatus.MISSING
            for item in evidence
        ):
            warnings.append("Missing written instruction; verbal instruction warning recorded.")

        zero_match_notice = bool(scope.zero_match or not scope.cited_boq_ids)
        zero_match_line = "No matching BOQ item was found; no BOQ ID is asserted." if zero_match_notice else ""
        body = "\n\n".join([
            "# Header\nVariation Request",
            f"## Instruction Summary\nWork: {instruction.work}\nRequested quantity: {instruction.requested_quantity}\nInstalled quantity: {instruction.installed_quantity}\nLocation: {instruction.location}\nRequester: {instruction.requester}",
            f"## Scope Justification\nLabel: {scope.scope_label.value}\nRationale: {scope.rationale}\nClause IDs: {', '.join(scope.cited_clause_ids) or 'None'}\nBOQ IDs: {', '.join(scope.cited_boq_ids) or 'None'}\n{zero_match_line}".rstrip(),
            "## Evidence Checklist\n" + "\n".join(f"- {item.name}: {item.status.value}" for item in evidence),
            f"## Decision-Support Disclaimer\n{self.DISCLAIMER}",
            "## Sign-off\nQS: ____________________\nPM: ____________________",
        ])
        return VariationDraft(
            draft_id=f"{case_id}-draft-1", case_id=case_id, version=1,
            title="Variation Request", body_markdown=body,
            zero_boq_match_notice=zero_match_notice, warnings=warnings,
            disclaimer=self.DISCLAIMER, created_by_role=UserRole.SYSTEM,
        )
