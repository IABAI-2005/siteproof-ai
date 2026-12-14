"""Create the deterministic synthetic project used by demos and evaluation."""

import json
from pathlib import Path


def build_seed_payload() -> tuple[dict, list[dict], list[dict]]:
    project = {"project_id": "seed-project-01", "name": "Cairo Office Fit-Out", "description": "Synthetic evaluation project", "is_seed": True}
    clauses = []
    for number in range(1, 21):
        procedural = number == 20
        clauses.append({
            "clause_id": f"Clause-{number}.1", "project_id": project["project_id"],
            "title": "Written notice" if procedural else f"Work package {number}",
            "text": "Written variation notice is required." if procedural else f"Work package {number} covers construction quantities and specifications.",
            "page_num": number, "required_evidence_hints": ["written_instruction"] if procedural else [],
        })
    boq = [{"item_code": f"BOQ-{number:02d}", "project_id": project["project_id"], "description": f"Synthetic work item {number}", "unit": "nr", "quantity": float(number * 10), "unit_rate": float(number * 100), "section": "General" if number < 16 else "Electrical"} for number in range(1, 31)]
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
