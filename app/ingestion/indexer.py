"""Persist project documents in SQLite and, when installed, ChromaDB."""

from app.db.repository import Repository
from app.domain.models import BOQItem, ContractClause, Project


def index_project(project: Project, clauses: list[ContractClause], boq_items: list[BOQItem], repository: Repository, chroma_path: str | None = None) -> dict[str, int | bool]:
    repository.save_project(project)
    for clause in clauses:
        repository.save_clause(clause)
    for item in boq_items:
        repository.save_boq_item(item)
    chroma_indexed = False
    try:
        import chromadb
        client = chromadb.PersistentClient(path=chroma_path or "./data/chroma")
        collection = client.get_or_create_collection(f"project-{project.project_id}")
        documents = [clause.text for clause in clauses] + [item.description for item in boq_items]
        ids = [clause.clause_id for clause in clauses] + [item.item_code for item in boq_items]
        if documents:
            collection.upsert(ids=ids, documents=documents)
        chroma_indexed = True
    except ImportError:
        # SQLite remains authoritative; Chroma is an optional local accelerator.
        pass
    return {"clauses": len(clauses), "boq_items": len(boq_items), "chroma_indexed": chroma_indexed}
