"""Shared objects the API works with: run store, checkpointer, compiled graph and served folders."""

import sqlite3
from pathlib import Path
from typing import List

from langgraph.checkpoint.sqlite import SqliteSaver

from app.core.env_config import env_path
from app.core.terminal_logging import configure_terminal_logging
from app.runs.store import RunStore
from app.workflow.pipeline import build_sdlc_graph

WORKFLOW_ORDER: List[str] = [
    "jira_ingestion",
    "jira_analysis",
    "code_analysis",
    "code_development",
    "code_review",
    "stp_preparation",
    "stp_execution",
    "jira_closure",
]

configure_terminal_logging()

RUN_DATABASE_PATH = env_path(
    "RUN_DATABASE_PATH",
    Path(__file__).resolve().parents[2] / "data" / "run_history.sqlite3",
)
run_store = RunStore(RUN_DATABASE_PATH)
_checkpointer_connection = sqlite3.connect(
    str(RUN_DATABASE_PATH), check_same_thread=False, timeout=30
)
_checkpointer_connection.execute("PRAGMA busy_timeout = 30000")
checkpointer = SqliteSaver(_checkpointer_connection)
checkpointer.setup()
graph = build_sdlc_graph(checkpointer=checkpointer, event_store=run_store)

ATTACHMENTS_DIR = (Path(__file__).resolve().parents[1] / "attachments").resolve()
ATTACHMENTS_DIR.mkdir(exist_ok=True, parents=True)

STP_OUTPUT_DIR = env_path("STP_OUTPUT_DIR", Path(__file__).resolve().parents[1] / "agents" / "Output").resolve()
STP_OUTPUT_DIR.mkdir(exist_ok=True, parents=True)
