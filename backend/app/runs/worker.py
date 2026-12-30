"""Execute one workflow graph invocation in an isolated process."""

import json
import logging
import sqlite3
import sys

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.workflow.pipeline import build_sdlc_graph
from app.runs.store import RunStore
from app.core.terminal_logging import configure_terminal_logging


logger = logging.getLogger(__name__)


def _stream_invocation(graph, invocation, config, event_store, run_id: str) -> None:
    for _ in graph.stream(invocation, config=config, stream_mode="values"):
        event_store.append_event(run_id, "state", {})


def main() -> int:
    configure_terminal_logging()
    request = json.load(sys.stdin)
    connection = sqlite3.connect(
        request["database_path"], check_same_thread=False, timeout=30
    )
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        checkpointer = SqliteSaver(connection)
        checkpointer.setup()
        event_store = RunStore(request["database_path"])
        graph = build_sdlc_graph(
            checkpointer=checkpointer,
            event_store=event_store,
        )
        config = {"configurable": {"thread_id": request["thread_id"]}}

        if request["operation"] == "start":
            invocation = request["state"]
        elif request["operation"] == "command":
            invocation = Command(
                resume=request["resume"],
                update=request.get("update") or {},
            )
        elif request["operation"] == "continue":
            invocation = None
        else:
            raise ValueError(f"Unknown workflow worker operation: {request['operation']}")
        _stream_invocation(
            graph,
            invocation,
            config,
            event_store,
            request["thread_id"],
        )
        return 0
    except Exception:
        logger.exception("Workflow worker invocation failed")
        return 1
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
