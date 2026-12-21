"""Execute one workflow graph invocation in an isolated process."""

import json
import sqlite3
import sys
import traceback

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.graph.workflow import build_sdlc_graph


def main() -> int:
    request = json.load(sys.stdin)
    connection = sqlite3.connect(
        request["database_path"], check_same_thread=False, timeout=30
    )
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        checkpointer = SqliteSaver(connection)
        checkpointer.setup()
        graph = build_sdlc_graph(checkpointer=checkpointer)
        config = {"configurable": {"thread_id": request["thread_id"]}}

        if request["operation"] == "start":
            graph.invoke(request["state"], config=config)
        elif request["operation"] == "command":
            graph.invoke(
                Command(
                    resume=request["resume"],
                    update=request.get("update") or {},
                ),
                config=config,
            )
        elif request["operation"] == "continue":
            graph.invoke(None, config=config)
        else:
            raise ValueError(f"Unknown workflow worker operation: {request['operation']}")
        return 0
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        traceback.print_exc()
        return 1
    finally:
        connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
