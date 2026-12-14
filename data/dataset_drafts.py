"""Write the initial, explicitly unreviewed evaluation dataset drafts."""

import json
from pathlib import Path


def write_drafts(root: str | Path = Path(__file__).parent) -> None:
    root = Path(root)
    for split, count in (("dev_set", 6), ("test_set", 10)):
        directory = root / split
        directory.mkdir(parents=True, exist_ok=True)
        for index in range(1, count + 1):
            label = ["Within scope", "Possibly additional", "Ambiguous", "Insufficient information"][index % 4]
            case = {
                "case_id": f"{split.upper()}-{index:03d}",
                "project_id": "seed-project-01",
                "language": "en" if index % 3 else "mixed_ar_en",
                "modality": "TEXT",
                "initial_input": f"Please review synthetic work item {index} at Floor {index}.",
                "simulated_engineer_responses": {"round_1": {"requester": "Eng. Test", "installed_quantity": 0, "photo_attached": True}},
                "ground_truth": {
                    "extracted_fields": {"work": f"Synthetic work item {index}", "requested_quantity": index, "location": f"Floor {index}", "form": "written"},
                    "expected_scope_label": label,
                    "expected_clause_ids": [f"Clause-{(index % 19) + 1}.1"],
                    "expected_boq_ids": [f"BOQ-{(index % 30) + 1:02d}"],
                    "expected_missing_evidence_initial": [],
                    "has_conflict": label == "Ambiguous",
                },
                "label_status": "DRAFT",
                "review_note": "Ground-truth labels require team review before evaluation reporting.",
            }
            (directory / f"{index:03d}.json").write_text(json.dumps(case, indent=2), encoding="utf-8")


if __name__ == "__main__":
    write_drafts()
