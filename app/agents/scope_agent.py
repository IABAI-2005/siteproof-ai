"""Scope and evidence assessment using indexed contract and BOQ context."""

import json
import re

from app.domain.enums import EvidenceStatus, ScopeLabel
from app.domain.models import EvidenceItem, InstructionRecord, ScopeAssessment


class ScopeAgent:
    def __init__(self, llm_client, repository):
        self.llm_client = llm_client
        self.repository = repository

    def _indexed_context(self, project_id: str) -> tuple[list[dict], list[dict]]:
        clauses = self.repository.connection.execute(
            "SELECT payload FROM clauses WHERE project_id = ? ORDER BY clause_id", (project_id,)
        ).fetchall()
        boq_items = self.repository.connection.execute(
            "SELECT payload FROM boq_items WHERE project_id = ? ORDER BY item_code", (project_id,)
        ).fetchall()
        return (
            [json.loads(row["payload"]) for row in clauses],
            [json.loads(row["payload"]) for row in boq_items],
        )

    @staticmethod
    def _extract_clause_quantities(clause_text: str, unit: str) -> list[float]:
        unit_pattern = re.compile(rf"(?<![\w.])(\d+(?:\.\d+)?)\s*{re.escape(unit)}\b", re.IGNORECASE)
        explicit_pattern = re.compile(
            r"\bquantity\b[^.\n;]*?\b(?:is|of|=|:)\s*(\d+(?:\.\d+)?)(?![\w.])",
            re.IGNORECASE,
        )
        matches = unit_pattern.findall(clause_text) or explicit_pattern.findall(clause_text)
        return [float(raw_value) for raw_value in matches]

    @classmethod
    def _find_quantity_conflicts(
        cls,
        clauses: list[dict],
        boq_items: list[dict],
    ) -> list[tuple[dict, dict, float]]:
        conflicts: list[tuple[dict, dict, float]] = []
        for clause in clauses:
            clause_lower = clause["text"].casefold()
            for boq_item in boq_items:
                description = boq_item.get("description", "").strip().casefold()
                unit = boq_item.get("unit", "").strip()
                if not description or description not in clause_lower or not unit:
                    continue
                for contract_quantity in cls._extract_clause_quantities(clause["text"], unit):
                    if contract_quantity != boq_item["quantity"]:
                        conflicts.append((clause, boq_item, contract_quantity))
        return conflicts

    def assess(self, project_id: str, case_id: str, instruction: InstructionRecord):
        clauses, boq_items = self._indexed_context(project_id)
        prompt = (
            "Assess construction scope against the indexed contract clauses and BOQ. "
            "Classify quantity or specification conflicts as Ambiguous, distinguish procedural "
            "notice clauses from scope conflicts, and cite only retrieved IDs.\n"
            f"Instruction:\n{instruction.model_dump_json()}\n"
            f"Contract clauses:\n{clauses}\nBOQ items:\n{boq_items}"
        )
        result = self.llm_client.generate_structured(prompt, ScopeAssessment)
        assessment = result if isinstance(result, ScopeAssessment) else ScopeAssessment.model_validate(result)
        quantity_conflicts = self._find_quantity_conflicts(clauses, boq_items)
        if quantity_conflicts:
            clause, item, contract_quantity = quantity_conflicts[0]
            assessment = assessment.model_copy(update={
                "scope_label": ScopeLabel.AMBIGUOUS,
                "conflict_detected": True,
                "conflict_summary": (
                    f"Contract quantity {contract_quantity:g} conflicts with BOQ quantity {item['quantity']:g}."
                ),
                "cited_clause_ids": list(dict.fromkeys([*assessment.cited_clause_ids, clause["clause_id"]])),
                "cited_boq_ids": list(dict.fromkeys([*assessment.cited_boq_ids, item["item_code"]])),
            })
        return assessment, self._build_evidence(case_id, instruction, clauses, assessment.cited_clause_ids)

    @staticmethod
    def _build_evidence(
        case_id: str,
        instruction: InstructionRecord,
        clauses: list[dict],
        cited_clause_ids: list[str] | None = None,
    ) -> list[EvidenceItem]:
        def status_for(value) -> EvidenceStatus:
            return EvidenceStatus.PRESENT if value not in (None, "") else EvidenceStatus.MISSING

        evidence = [
            EvidenceItem(
                evidence_id="requester_identity", case_id=case_id, name="Requester identity",
                source="instruction", status=status_for(instruction.requester),
            ),
            EvidenceItem(
                evidence_id="installed_quantity", case_id=case_id, name="Installed quantity",
                source="instruction", status=status_for(instruction.installed_quantity),
            ),
            EvidenceItem(
                evidence_id="photo", case_id=case_id, name="Site photo",
                source="case intake", status=EvidenceStatus.MISSING,
            ),
        ]
        written_required = any("written_instruction" in clause.get("required_evidence_hints", []) for clause in clauses)
        evidence.append(EvidenceItem(
            evidence_id="written_instruction", case_id=case_id, name="Written instruction",
            source="contract" if written_required else "case intake",
            status=EvidenceStatus.MISSING if instruction.form.value == "verbal" else EvidenceStatus.PRESENT,
        ))
        seen_ids = {item.evidence_id for item in evidence}
        cited_set = set(cited_clause_ids or [])
        for clause in clauses:
            if clause["clause_id"] not in cited_set:
                continue
            for hint in clause.get("required_evidence_hints", []):
                if hint and hint not in seen_ids:
                    seen_ids.add(hint)
                    evidence.append(EvidenceItem(
                        evidence_id=hint, case_id=case_id,
                        name=hint.replace("_", " ").capitalize(),
                        source=clause["clause_id"], status=EvidenceStatus.MISSING,
                    ))
        return evidence
