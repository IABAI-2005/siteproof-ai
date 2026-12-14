"""Deterministic contract PDF/text clause parser."""

import re
from pathlib import Path

from app.domain.models import ContractClause

CLAUSE_RE = re.compile(r"^\s*(?:Clause\s+|Section\s+)?(?P<id>\d+(?:\.\d+)+)\s*[-:.)]?\s*(?P<title>.*)$", re.I)


def parse_contract_text(text: str, project_id: str) -> list[ContractClause]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    clauses: list[ContractClause] = []
    current_id: str | None = None
    current_title = ""
    current_body: list[str] = []

    def flush() -> None:
        nonlocal current_id, current_title, current_body
        if current_id and current_body:
            clauses.append(ContractClause(
                clause_id=current_id, project_id=project_id, title=current_title,
                text=" ".join(current_body), required_evidence_hints=[]))

    for line in lines:
        match = CLAUSE_RE.match(line)
        if match and (line.lower().startswith(("clause", "section")) or "." in match.group("id")):
            flush()
            current_id = f"Clause-{match.group('id')}"
            current_title = match.group("title") or "Contract clause"
            current_body = []
        else:
            if current_id is None:
                current_id = "Page-1-Chunk-1"
                current_title = "Unnumbered contract section"
            current_body.append(line)
    flush()
    if not clauses and text.strip():
        clauses.append(ContractClause(
            clause_id="Page-1-Chunk-1", project_id=project_id,
            title="Unnumbered contract section", text=text.strip()))
    return clauses


def parse_contract_pdf(path: str | Path, project_id: str) -> list[ContractClause]:
    try:
        import fitz
    except ImportError as error:
        raise RuntimeError("Install PyMuPDF to parse contract PDFs") from error
    document = fitz.open(path)
    clauses: list[ContractClause] = []
    for page_index, page in enumerate(document, start=1):
        page_clauses = parse_contract_text(page.get_text(), project_id)
        if page_clauses:
            for clause_index, clause in enumerate(page_clauses, start=1):
                if clause.clause_id.startswith("Clause-Page"):
                    clause.clause_id = f"Page-{page_index}-Chunk-{clause_index}"
                clause.page_num = page_index
                clauses.append(clause)
    return clauses
