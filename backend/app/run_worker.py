"""Execute one workflow graph invocation in an isolated process."""

import json
import sqlite3
import sys
import traceback

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.graph.workflow import build_sdlc_graph
from app.run_store import RunStore


def _stream_invocation(graph, invocation, config, event_store, run_id: str) -> None:
    for _ in graph.stream(invocation, config=config, stream_mode="values"):
        event_store.append_event(run_id, "state", {})


def main() -> int:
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
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        traceback.print_exc()
        return 1
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
