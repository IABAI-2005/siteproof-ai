import csv

from app.db.database import connect
from app.db.repository import Repository
from app.domain.models import BOQItem, ContractClause, Project
from app.ingestion.boq_parser import parse_boq_file, parse_boq_rows
from app.ingestion.contract_parser import parse_contract_text
from app.ingestion.indexer import index_project
from data.seed_project.seed import build_seed_payload


def test_contract_numbered_and_unnumbered_fallback():
    numbered = parse_contract_text("Clause 1.1 General requirements\nWritten notice required.", "P-1")
    unnumbered = parse_contract_text("A contract section without a number.", "P-1")
    assert numbered[0].clause_id == "Clause-1.1"
    assert unnumbered[0].clause_id == "Page-1-Chunk-1"


def test_boq_mapping_and_validation(tmp_path):
    path = tmp_path / "boq.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["code", "desc", "unit", "qty", "rate", "location"])
        writer.writeheader()
        writer.writerow({"code": "A-1", "desc": "Concrete", "unit": "m3", "qty": "2", "rate": "100", "location": "Ground"})
    items = parse_boq_file(path, "P-1", {"item_code": "code", "description": "desc", "quantity": "qty", "unit_rate": "rate", "section": "location"})
    assert items[0].item_code == "A-1"
    try:
        parse_boq_rows([{"item_code": "A-1"}], "P-1")
    except ValueError as error:
        assert "Missing required BOQ columns" in str(error)
    else:
        raise AssertionError("missing-column validation did not fail")


def test_seed_counts_and_indexer():
    project_data, clause_data, boq_data = build_seed_payload()
    project = Project(**project_data)
    clauses = [ContractClause(**item) for item in clause_data]
    items = [BOQItem(**item) for item in boq_data]
    repository = Repository(connect(":memory:"))
    index_project(project, clauses, items, repository)
    assert repository.count("clauses") == 20
    assert repository.count("boq_items") == 30
