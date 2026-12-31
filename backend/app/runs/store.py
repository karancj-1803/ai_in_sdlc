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

INCOMPLETE_RUN_STATUSES = (
    "running",
    "pause_requested",
    "paused",
    "awaiting_approval",
    "paused_for_retry",
    "failed",
)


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
                    pause_requested INTEGER NOT NULL DEFAULT 0,
                    {output_columns}
                )
                """
            )
            existing_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(workflow_runs)")
            }
            if "pause_requested" not in existing_columns:
                connection.execute(
                    "ALTER TABLE workflow_runs ADD COLUMN "
                    "pause_requested INTEGER NOT NULL DEFAULT 0"
                )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_workflow_runs_status_updated "
                "ON workflow_runs(status, updated_at DESC)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS workflow_run_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_workflow_run_events_run_id_event_id "
                "ON workflow_run_events(run_id, event_id)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS workflow_run_config_snapshots (
                    run_id TEXT PRIMARY KEY,
                    snapshot_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def save_config_snapshot(
        self, run_id: str, snapshot: Mapping[str, Any]
    ) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO workflow_run_config_snapshots (run_id, snapshot_json, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    snapshot_json = excluded.snapshot_json,
                    created_at = excluded.created_at
                """,
                (
                    run_id,
                    json.dumps(snapshot, ensure_ascii=False, default=str),
                    _utc_now(),
                ),
            )

    def get_config_snapshot(self, run_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT snapshot_json FROM workflow_run_config_snapshots WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return json.loads(row["snapshot_json"]) if row else None

    def append_event(self, run_id: str, event_type: str, payload: Mapping[str, Any]) -> int:
        with self._connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO workflow_run_events (run_id, event_type, payload, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    run_id,
                    event_type,
                    json.dumps(payload, ensure_ascii=False, default=str),
                    _utc_now(),
                ),
            )
            return int(cursor.lastrowid)

    def get_events_after(
        self, run_id: str, after_event_id: int, limit: int = 100
    ) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT event_id, event_type, payload, created_at
                FROM workflow_run_events
                WHERE run_id = ? AND event_id > ?
                ORDER BY event_id
                LIMIT ?
                """,
                (run_id, after_event_id, limit),
            ).fetchall()
        return [
            {
                **dict(row),
                "payload": json.loads(row["payload"]),
            }
            for row in rows
        ]

    def get_event_snapshot(self, run_id: str) -> tuple[int, list[dict[str, Any]]]:
        with self._connection() as connection:
            connection.execute("BEGIN")
            latest = connection.execute(
                "SELECT COALESCE(MAX(event_id), 0) FROM workflow_run_events WHERE run_id = ?",
                (run_id,),
            ).fetchone()[0]
            rows = connection.execute(
                """
                SELECT event_id, payload, created_at
                FROM workflow_run_events
                WHERE run_id = ? AND event_type IN ('log', 'agent_started')
                ORDER BY event_id
                """,
                (run_id,),
            ).fetchall()
        return int(latest), [
            {
                "event_id": int(row["event_id"]),
                "message": json.loads(row["payload"]).get("message", ""),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def get_latest_agent_started_at(self, run_id: str, agent_name: str) -> str | None:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT event_type, payload, created_at
                FROM workflow_run_events
                WHERE run_id = ? AND event_type IN ('agent_started', 'agent_finished')
                ORDER BY event_id DESC
                """,
                (run_id,),
            ).fetchall()
        for row in rows:
            payload = json.loads(row["payload"])
            if payload.get("agent") == agent_name:
                if row["event_type"] == "agent_finished":
                    return None
                return payload.get("started_at") or row["created_at"]
        return None

    def save_run(
        self,
        run_id: str,
        ticket_id: str,
        state: Mapping[str, Any],
        *,
        is_terminal: bool = False,
        failed: bool = False,
        paused: bool = False,
    ) -> None:
        now = _utc_now()
        state_finished_at = state.get("run_finished_at")
        if failed:
            status = "failed"
        elif state.get("human_decision") == "rejected":
            status = "rejected"
        elif paused:
            status = "paused"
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
            "pause_requested": int(paused),
            **output_values,
        }
        columns = list(values)
        updates = [
            f"{column} = excluded.{column}"
            for column in columns
            if column not in {"run_id", "status", "pause_requested"}
        ]
        updates.extend(
            [
                "status = CASE "
                "WHEN workflow_runs.pause_requested = 1 "
                "AND excluded.status NOT IN ('completed', 'failed', 'rejected') "
                "THEN 'paused' ELSE excluded.status END",
                "pause_requested = CASE "
                "WHEN excluded.status IN ('completed', 'failed', 'rejected') THEN 0 "
                "WHEN workflow_runs.pause_requested = 1 OR excluded.pause_requested = 1 "
                "THEN 1 ELSE 0 END",
            ]
        )
        placeholders = ", ".join("?" for _ in columns)

        with self._connection() as connection:
            connection.execute(
                f"""
                INSERT INTO workflow_runs ({", ".join(columns)})
                VALUES ({placeholders})
                ON CONFLICT(run_id) DO UPDATE SET {", ".join(updates)}
                """,
                [values[column] for column in columns],
            )

    def mark_failed(self, run_id: str) -> None:
        now = _utc_now()
        with self._connection() as connection:
            connection.execute(
                "UPDATE workflow_runs SET status = ?, updated_at = ?, "
                "finished_at = COALESCE(finished_at, ?), pause_requested = 0 "
                "WHERE run_id = ?",
                ("failed", now, now, run_id),
            )

    def request_pause(self, run_id: str) -> bool:
        return self.pause_run(run_id) == "pause_requested"

    def pause_run(self, run_id: str, *, at_checkpoint: bool = False) -> str | None:
        now = _utc_now()
        with self._connection() as connection:
            for _ in range(2):
                row = connection.execute(
                    "SELECT status FROM workflow_runs WHERE run_id = ?", (run_id,)
                ).fetchone()
                if row is None:
                    return None
                current_status = row["status"]
                if current_status in {"paused", "pause_requested"}:
                    return current_status
                if current_status not in {"running", "awaiting_approval", "paused_for_retry"}:
                    return None
                if at_checkpoint or current_status in {"awaiting_approval", "paused_for_retry"}:
                    target_status = "paused"
                elif current_status == "running":
                    target_status = "pause_requested"
                else:
                    return None

                cursor = connection.execute(
                    "UPDATE workflow_runs SET status = ?, pause_requested = 1, updated_at = ? "
                    "WHERE run_id = ? AND status = ?",
                    (target_status, now, run_id, current_status),
                )
                if cursor.rowcount == 1:
                    return target_status
            row = connection.execute(
                "SELECT status FROM workflow_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row and row["status"] in {"paused", "pause_requested"}:
                return row["status"]
        return None

    def resume_run(self, run_id: str, status: str) -> bool:
        if status not in {"running", "awaiting_approval", "paused_for_retry"}:
            raise ValueError(f"Unsupported resumed run status: {status}")
        now = _utc_now()
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE workflow_runs SET status = ?, pause_requested = 0, updated_at = ? "
                "WHERE run_id = ? AND status = 'paused'",
                (status, now, run_id),
            )
        return cursor.rowcount == 1

    def list_incomplete_runs(self, limit: int | None = 3) -> list[dict[str, Any]]:
        statuses = ", ".join("?" for _ in INCOMPLETE_RUN_STATUSES)
        query = (
            "SELECT run_id, ticket_id, status, current_step, started_at, updated_at "
            f"FROM workflow_runs WHERE status IN ({statuses}) "
            "ORDER BY updated_at DESC"
        )
        parameters: tuple[Any, ...] = INCOMPLETE_RUN_STATUSES
        if limit is not None:
            query += " LIMIT ?"
            parameters += (limit,)
        with self._connection() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [dict(row) for row in rows]

    def list_runs(self) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT run_id, ticket_id, status, current_step, started_at, updated_at, finished_at
                FROM workflow_runs
                ORDER BY started_at DESC, updated_at DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_run(self, run_id: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM workflow_runs WHERE run_id = ?", (run_id,)
            )
            if cursor.rowcount == 0:
                return False
            connection.execute(
                "DELETE FROM workflow_run_events WHERE run_id = ?", (run_id,)
            )
            connection.execute(
                "DELETE FROM workflow_run_config_snapshots WHERE run_id = ?",
                (run_id,),
            )
        return True

    def count_incomplete_runs(self) -> int:
        statuses = ", ".join("?" for _ in INCOMPLETE_RUN_STATUSES)
        with self._connection() as connection:
            row = connection.execute(
                f"SELECT COUNT(*) AS count FROM workflow_runs WHERE status IN ({statuses})",
                INCOMPLETE_RUN_STATUSES,
            ).fetchone()
        return int(row["count"])

    def mark_running(self, run_id: str) -> None:
        now = _utc_now()
        with self._connection() as connection:
            connection.execute(
                "UPDATE workflow_runs SET status = ?, updated_at = ? "
                "WHERE run_id = ? AND pause_requested = 0 "
                "AND status IN ('awaiting_approval', 'paused_for_retry', 'running')",
                ("running", now, run_id),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM workflow_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            return None

        run = dict(row)
        run["pause_requested"] = bool(run["pause_requested"])
        for column in AGENT_OUTPUT_COLUMNS.values():
            serialized_output = run[column]
            run[column] = json.loads(serialized_output) if serialized_output else None
        return run
