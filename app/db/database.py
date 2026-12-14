"""SQLite connection and schema initialization."""

import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (project_id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS clauses (project_id TEXT NOT NULL, clause_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(project_id, clause_id));
CREATE TABLE IF NOT EXISTS boq_items (project_id TEXT NOT NULL, item_code TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(project_id, item_code));
CREATE TABLE IF NOT EXISTS cases (case_id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS variation_drafts (draft_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidence_items (evidence_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS agent_messages (message_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_events (event_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (reminder_id TEXT PRIMARY KEY, case_id TEXT NOT NULL, payload TEXT NOT NULL);
"""


def connect(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    connection.commit()
    return connection
