"""Terminal and per-ticket file logging for agent runs."""

import json
import logging
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

TERMINAL_LOGGER_NAME = "jira_agent_terminal"


LOGS_DIR = Path(__file__).resolve().parents[2] / "logs"


_TERMINAL_LOG_CONTEXT: ContextVar[tuple[str, str, str] | None] = ContextVar(
    "terminal_log_context", default=None
)


class _TerminalContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        run_id, agent_name, ticket_id = _TERMINAL_LOG_CONTEXT.get() or ("-", "-", "-")
        if not hasattr(record, "run_id"):
            record.run_id = run_id
        if not hasattr(record, "agent_name"):
            record.agent_name = agent_name
        if not hasattr(record, "ticket_id"):
            record.ticket_id = ticket_id
        return True


@contextmanager
def agent_terminal_context(
    run_id: str | None, agent_name: str, ticket_id: str | None
) -> Iterator[None]:
    token = _TERMINAL_LOG_CONTEXT.set(
        (run_id or "-", (agent_name or "unknown").upper(), ticket_id or "UNKNOWN")
    )
    try:
        yield
    finally:
        _TERMINAL_LOG_CONTEXT.reset(token)


def configure_terminal_logging() -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(_TerminalContextFilter())
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)s | run=%(run_id)s ticket=%(ticket_id)s "
            "agent=%(agent_name)s | %(message)s"
        )
    )
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    return logging.getLogger(TERMINAL_LOGGER_NAME)


def _safe_ticket_id(ticket_id: str | None) -> str:
    safe_value = str(ticket_id or "UNKNOWN").strip() or "UNKNOWN"
    return safe_value.replace("/", "_").replace("\\", "_")


def reset_ticket_log_file(ticket_id: str | None):
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    file_path = LOGS_DIR / f"{_safe_ticket_id(ticket_id)}_logs.txt"
    if file_path.exists():
        file_path.unlink()


def _write_ticket_log_file(ticket_id: str | None, agent_name: str, phase: str, input_data: Any = None, output_data: Any = None, error: str | None = None):
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    file_path = LOGS_DIR / f"{_safe_ticket_id(ticket_id)}_logs.txt"
    block = [
        "\n" + "=" * 120,
        f"timestamp: {datetime.now().isoformat(timespec='seconds')}",
        f"agent: {agent_name}",
        f"phase: {phase}",
        f"ticket_id: {ticket_id or 'UNKNOWN'}",
        "-" * 120,
    ]

    if input_data is not None:
        block.append("input:")
        block.append(json.dumps(input_data, ensure_ascii=False, indent=2, default=str))

    if output_data is not None:
        block.append("output:")
        block.append(json.dumps(output_data, ensure_ascii=False, indent=2, default=str))

    if error:
        block.append("error:")
        block.append(str(error))

    block.append("=" * 120)
    with file_path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(block) + "\n")


def log_agent_message(message: str, *, level: int = logging.INFO) -> None:
    logging.getLogger(TERMINAL_LOGGER_NAME).log(level, "%s", message)


def log_agent_terminal(
    agent_name: str,
    stage: str,
    ticket_id: str | None = None,
    payload: Any = None,
    error: str | None = None,
):
    logger = logging.getLogger(TERMINAL_LOGGER_NAME)
    agent = (agent_name or "unknown").upper()
    messages = {
        "start": "started",
        "requested": "waiting for approval",
        "approved": "approved",
        "drafted": "generated a draft awaiting approval",
        "rerun": "rerun requested",
        "complete": "completed",
        "end": "completed",
        "rejected": "rejected",
    }
    context = _TERMINAL_LOG_CONTEXT.get()
    run_id, _, current_ticket = context or ("-", "-", "UNKNOWN")
    extra = {
        "run_id": run_id,
        "agent_name": agent,
        "ticket_id": ticket_id or current_ticket,
    }

    if stage == "error":
        logger.error("%s failed | %s", agent, error or "unknown error", extra=extra)
    elif stage == "warning":
        logger.warning("%s | %s", agent, error or "warning", extra=extra)
    else:
        logger.info(
            "%s %s",
            agent,
            messages.get(stage, stage.replace("_", " ")),
            extra=extra,
        )


def log_agent_file(agent_name: str, phase: str, ticket_id: str | None = None, input_data: Any = None, output_data: Any = None, error: str | None = None):
    _write_ticket_log_file(ticket_id, agent_name, phase, input_data=input_data, output_data=output_data, error=error)


def log_rag_results(ticket_id: str | None, retrieved_context: list[dict[str, Any]] | None):
    log_agent_message(
        f"RAG search completed successfully | result_count={len(retrieved_context or [])}"
    )
