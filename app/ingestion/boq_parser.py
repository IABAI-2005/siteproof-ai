"""Deterministic BOQ CSV/Excel parser with explicit column mapping."""

import csv
from pathlib import Path
from typing import Any

from app.domain.models import BOQItem

REQUIRED_COLUMNS = {"item_code", "description", "unit", "quantity", "unit_rate", "section"}


def validate_columns(columns: set[str], mapping: dict[str, str] | None = None) -> dict[str, str]:
    mapping = mapping or {}
    resolved = {required: mapping.get(required, required) for required in REQUIRED_COLUMNS}
    missing = [required for required, source in resolved.items() if source not in columns]
    if missing:
        raise ValueError(f"Missing required BOQ columns: {', '.join(sorted(missing))}")
    return resolved


def parse_boq_rows(rows: list[dict[str, Any]], project_id: str, mapping: dict[str, str] | None = None) -> list[BOQItem]:
    if not rows:
        raise ValueError("BOQ contains no data rows")
    resolved = validate_columns(set(rows[0]), mapping)
    items = []
    for row_number, row in enumerate(rows, start=2):
        try:
            items.append(BOQItem(
                item_code=str(row[resolved["item_code"]]).strip(), project_id=project_id,
                description=str(row[resolved["description"]]).strip(), unit=str(row[resolved["unit"]]).strip(),
                quantity=float(row[resolved["quantity"]]), unit_rate=float(row[resolved["unit_rate"]]),
                section=str(row[resolved["section"]]).strip()))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid BOQ row {row_number}: {error}") from error
    return items


def parse_boq_file(path: str | Path, project_id: str, mapping: dict[str, str] | None = None) -> list[BOQItem]:
    path = Path(path)
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return parse_boq_rows(list(csv.DictReader(handle)), project_id, mapping)
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        try:
            import openpyxl
        except ImportError as error:
            raise RuntimeError("Install openpyxl to parse Excel BOQs") from error
        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
        rows = list(workbook.active.values)
        if not rows:
            raise ValueError("BOQ contains no rows")
        return parse_boq_rows([dict(zip(rows[0], row)) for row in rows[1:] if any(row)], project_id, mapping)
    raise ValueError("Unsupported BOQ format; use CSV or XLSX")
