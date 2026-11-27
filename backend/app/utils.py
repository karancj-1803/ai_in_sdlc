import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any


def flatten_json(obj, prefix='', delimiter='.'):
    out = {}
    for key, value in obj.items():
        new_key = f"{prefix}{delimiter}{key}" if prefix else key
        if isinstance(value, dict):
            out.update(flatten_json(value, new_key, delimiter))
        elif isinstance(value, list):
            for i, item in enumerate(value):
                list_key = f"{new_key}[{i}]"
                if isinstance(item, dict):
                    out.update(flatten_json(item, list_key, delimiter))
                else:
                    out[list_key] = item
        else:
            out[new_key] = value
    return out


TERMINAL_LOGGER_NAME = "jira_agent_terminal"
LOGS_DIR = Path(__file__).resolve().parents[1] / "logs"


def configure_terminal_logging() -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        force=True,
    )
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


def log_agent_terminal(agent_name: str, stage: str, ticket_id: str | None = None, payload: Any = None, error: str | None = None):
    logger = logging.getLogger(TERMINAL_LOGGER_NAME)
    agent = (agent_name or "unknown").upper()
    ticket_label = ticket_id or "UNKNOWN"

    if stage in {"start", "requested"}:
        logger.info("[%s] %s started | ticket=%s", datetime.now().strftime("%H:%M:%S"), agent, ticket_label)
        return

    if stage in {"approved"}:
        logger.info("[%s] %s approved | ticket=%s", datetime.now().strftime("%H:%M:%S"), agent, ticket_label)
        return

    if stage in {"complete", "end", "rejected"}:
        logger.info("[%s] %s completed | ticket=%s", datetime.now().strftime("%H:%M:%S"), agent, ticket_label)
        return

    if stage == "error":
        logger.error("[%s] %s failed | ticket=%s | error=%s", datetime.now().strftime("%H:%M:%S"), agent, ticket_label, error or "unknown error")
        return


def log_agent_file(agent_name: str, phase: str, ticket_id: str | None = None, input_data: Any = None, output_data: Any = None, error: str | None = None):
    _write_ticket_log_file(ticket_id, agent_name, phase, input_data=input_data, output_data=output_data, error=error)


def log_rag_results(ticket_id: str | None, retrieved_context: list[dict[str, Any]] | None):
    logger = logging.getLogger(TERMINAL_LOGGER_NAME)
    ticket_label = ticket_id or "UNKNOWN"
    logger.info(
        "[%s] JIRA_ANALYSIS RAG search completed successfully | ticket=%s | result_count=%s",
        datetime.now().strftime("%H:%M:%S"),
        ticket_label,
        len(retrieved_context or []),
    )
