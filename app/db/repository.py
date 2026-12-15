"""Small typed repository over the SQLite persistence schema."""

import json
from typing import Any, TypeVar

from pydantic import BaseModel

from app.domain.models import (
    AgentMessage,
    AuditEvent,
    BOQItem,
    CaseRecord,
    ContractClause,
    EvidenceItem,
    Project,
    ReminderRecord,
    VariationDraft,
)

T = TypeVar("T", bound=BaseModel)


class Repository:
    def __init__(self, connection):
        self.connection = connection

    def _put(self, table: str, key_column: str, key: str, payload: BaseModel, extra: tuple[Any, ...] = ()) -> None:
        columns = [key_column, "payload"]
        values: list[Any] = [key, payload.model_dump_json()]
        if table == "clauses":
            columns = ["project_id", "clause_id", "payload"]
            values = [payload.project_id, key, payload.model_dump_json()]
        elif table == "boq_items":
            columns = ["project_id", "item_code", "payload"]
            values = [payload.project_id, key, payload.model_dump_json()]
        elif table == "variation_drafts":
            columns = ["draft_id", "case_id", "version", "payload"]
            values = [payload.draft_id, payload.case_id, payload.version, payload.model_dump_json()]
        elif table in {"evidence_items", "agent_messages", "audit_events", "reminders"}:
            columns = [key_column, "case_id", "payload"]
            values = [key, payload.case_id, payload.model_dump_json()]
        placeholders = ",".join("?" for _ in values)
        updates = ",".join(f"{c}=excluded.{c}" for c in columns[1:])
        sql = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders}) ON CONFLICT DO UPDATE SET {updates}"
        self.connection.execute(sql, values)
        self.connection.commit()

    def save_project(self, item: Project) -> None: self._put("projects", "project_id", item.project_id, item)
    def save_clause(self, item: ContractClause) -> None: self._put("clauses", "clause_id", item.clause_id, item)
    def save_boq_item(self, item: BOQItem) -> None: self._put("boq_items", "item_code", item.item_code, item)
    def save_case(self, item: CaseRecord) -> None: self._put("cases", "case_id", item.case_id, item)
    def save_draft(self, item: VariationDraft) -> None: self._put("variation_drafts", "draft_id", item.draft_id, item)
    def save_evidence(self, item: EvidenceItem) -> None: self._put("evidence_items", "evidence_id", item.evidence_id, item)
    def save_message(self, item: AgentMessage) -> None: self._put("agent_messages", "message_id", item.message_id, item)
    def save_audit(self, item: AuditEvent) -> None: self._put("audit_events", "event_id", item.event_id, item)
    def save_reminder(self, item: ReminderRecord) -> None: self._put("reminders", "reminder_id", item.reminder_id, item)

    def _get(self, table: str, key_column: str, key: str, model: type[T]) -> T | None:
        row = self.connection.execute(f"SELECT payload FROM {table} WHERE {key_column} = ?", (key,)).fetchone()
        return model.model_validate_json(row["payload"]) if row else None

    def get_project(self, key: str) -> Project | None: return self._get("projects", "project_id", key, Project)
    def get_case(self, key: str) -> CaseRecord | None: return self._get("cases", "case_id", key, CaseRecord)

    def list_projects(self) -> list[Project]:
        rows = self.connection.execute("SELECT payload FROM projects ORDER BY project_id").fetchall()
        return [Project.model_validate_json(row["payload"]) for row in rows]

    def list_clauses(self, project_id: str) -> list[ContractClause]:
        rows = self.connection.execute(
            "SELECT payload FROM clauses WHERE project_id=? ORDER BY clause_id", (project_id,),
        ).fetchall()
        return [ContractClause.model_validate_json(row["payload"]) for row in rows]

    def list_boq_items(self, project_id: str) -> list[BOQItem]:
        rows = self.connection.execute(
            "SELECT payload FROM boq_items WHERE project_id=? ORDER BY item_code", (project_id,),
        ).fetchall()
        return [BOQItem.model_validate_json(row["payload"]) for row in rows]

    def list_drafts(self, case_id: str) -> list[VariationDraft]:
        rows = self.connection.execute("SELECT payload FROM variation_drafts WHERE case_id=? ORDER BY version", (case_id,)).fetchall()
        return [VariationDraft.model_validate_json(row["payload"]) for row in rows]

    def list_messages(self, case_id: str) -> list[AgentMessage]:
        rows = self.connection.execute("SELECT payload FROM agent_messages WHERE case_id=? ORDER BY rowid", (case_id,)).fetchall()
        return [AgentMessage.model_validate_json(row["payload"]) for row in rows]

    def list_audits(self, case_id: str) -> list[AuditEvent]:
        rows = self.connection.execute("SELECT payload FROM audit_events WHERE case_id=? ORDER BY rowid", (case_id,)).fetchall()
        return [AuditEvent.model_validate_json(row["payload"]) for row in rows]

    def list_cases(self, project_id: str | None = None) -> list[CaseRecord]:
        rows = self.connection.execute("SELECT payload FROM cases ORDER BY rowid").fetchall()
        cases = [CaseRecord.model_validate_json(row["payload"]) for row in rows]
        if project_id is None:
            return cases
        return [case for case in cases if case.project_id == project_id]

    def list_reminders(self, project_id: str | None = None) -> list[ReminderRecord]:
        rows = self.connection.execute("SELECT payload FROM reminders ORDER BY rowid").fetchall()
        reminders = [ReminderRecord.model_validate_json(row["payload"]) for row in rows]
        if project_id is None:
            return reminders
        project_case_ids = {case.case_id for case in self.list_cases(project_id)}
        return [reminder for reminder in reminders if reminder.case_id in project_case_ids]

    def count(self, table: str) -> int:
        if table not in {"projects", "clauses", "boq_items", "cases", "variation_drafts", "evidence_items", "agent_messages", "audit_events", "reminders"}:
            raise ValueError("unsupported table")
        return int(self.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
