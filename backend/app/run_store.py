"""SQLite persistence for workflow run metadata and agent outputs."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping


AGENT_OUTPUT_COLUMNS = {
    "jira_ingestion": "jira_ingestion_output",
    "jira_analysis": "jira_analysis_output",
    "code_analysis": "code_analysis_output",
    "code_development": "code_development_output",
    "code_review": "code_review_output",
    "stp_preparation": "stp_preparation_output",
    "stp_execution": "stp_execution_output",
    "jira_closure": "jira_closure_output",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStore:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(str(self.database_path), timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 30000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        output_columns = ",\n".join(
            f"{column} TEXT" for column in AGENT_OUTPUT_COLUMNS.values()
        )
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                f"""
                CREATE TABLE IF NOT EXISTS workflow_runs (
                    run_id TEXT PRIMARY KEY,
                    ticket_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_step TEXT,
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    finished_at TEXT,
                    {output_columns}
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_workflow_runs_status_updated "
                "ON workflow_runs(status, updated_at DESC)"
            )

    def save_run(
        self,
        run_id: str,
        ticket_id: str,
        state: Mapping[str, Any],
        *,
        is_terminal: bool = False,
        failed: bool = False,
    ) -> None:
        now = _utc_now()
        state_finished_at = state.get("run_finished_at")
        if failed:
            status = "failed"
        elif state.get("human_decision") == "rejected":
            status = "rejected"
        elif state.get("pending_retry"):
            status = "paused_for_retry"
        elif state.get("error"):
            status = "failed"
        elif state_finished_at or is_terminal:
            status = "completed"
        elif state.get("pending_approval"):
            status = "awaiting_approval"
        else:
            status = "running"

        step_outputs = state.get("step_outputs")
        step_outputs = step_outputs if isinstance(step_outputs, Mapping) else {}
        output_values = {
            column: (
                json.dumps(step_outputs[agent], ensure_ascii=False)
                if step_outputs.get(agent) is not None
                else None
            )
            for agent, column in AGENT_OUTPUT_COLUMNS.items()
        }
        values = {
            "run_id": run_id,
            "ticket_id": ticket_id,
            "status": status,
            "current_step": state.get("current_step"),
            "started_at": state.get("run_started_at") or now,
            "updated_at": now,
            "finished_at": state_finished_at or (now if is_terminal or failed else None),
            **output_values,
        }
        columns = list(values)
        updates = ", ".join(
            f"{column} = excluded.{column}" for column in columns if column != "run_id"
        )
        placeholders = ", ".join("?" for _ in columns)

        with self._connection() as connection:
            connection.execute(
                f"""
                INSERT INTO workflow_runs ({", ".join(columns)})
                VALUES ({placeholders})
                ON CONFLICT(run_id) DO UPDATE SET {updates}
                """,
                [values[column] for column in columns],
            )

    def mark_failed(self, run_id: str) -> None:
        now = _utc_now()
        with self._connection() as connection:
            connection.execute(
                "UPDATE workflow_runs SET status = ?, updated_at = ?, "
                "finished_at = COALESCE(finished_at, ?) WHERE run_id = ?",
                ("failed", now, now, run_id),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None

        run = dict(row)
        for column in AGENT_OUTPUT_COLUMNS.values():
            serialized_output = run[column]
            run[column] = json.loads(serialized_output) if serialized_output else None
        return run
