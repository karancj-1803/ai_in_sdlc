import json
import logging
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator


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


def normalize_llm_usage(source: Any = None, *, provider: str = "unknown", model: str = "") -> dict[str, Any]:
    """Normalize provider-specific token metadata into the workflow contract."""
    if source is None:
        return {
            "provider": provider,
            "model": model,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "usage_available": False,
            "source": "unavailable",
            "call_count": 0,
        }

    if isinstance(source, dict):
        mapping = source
        mapping = mapping.get("usage_metadata") or mapping.get("usageMetadata") or mapping.get("token_usage") or mapping.get("tokenUsage") or mapping
    else:
        usage_metadata = getattr(source, "usage_metadata", None)
        response_metadata = getattr(source, "response_metadata", None)

        def object_to_mapping(obj: Any) -> dict[str, Any]:
            if isinstance(obj, dict):
                return obj
            model_dump = getattr(obj, "model_dump", None)
            if callable(model_dump):
                dumped = model_dump()
                if isinstance(dumped, dict):
                    return dumped
            to_dict = getattr(obj, "to_dict", None)
            if callable(to_dict):
                dumped = to_dict()
                if isinstance(dumped, dict):
                    return dumped
            if obj is not None:
                dumped = {}
                for key in (
                    "input_tokens", "output_tokens", "total_tokens",
                    "prompt_tokens", "completion_tokens", "promptTokenCount",
                    "prompt_token_count", "candidatesTokenCount", "candidates_token_count",
                    "totalTokenCount", "total_token_count", "promptTokens",
                    "completionTokens", "outputTokenCount", "inputTokenCount",
                    "totalTokens", "call_count",
                ):
                    value = getattr(obj, key, None)
                    if value is not None:
                        dumped[key] = value
                if dumped:
                    return dumped
            return {}

        mapping = object_to_mapping(usage_metadata)
        if not mapping and isinstance(response_metadata, dict):
            mapping = response_metadata.get("usage_metadata") or response_metadata.get("token_usage") or response_metadata
        elif not mapping:
            mapping = object_to_mapping(response_metadata)

    def first_int(*keys: str) -> int:
        for key in keys:
            value = mapping.get(key) if isinstance(mapping, dict) else None
            if isinstance(value, (int, float)):
                return int(value)
            if isinstance(value, str):
                try:
                    return int(value)
                except ValueError:
                    continue
        return 0

    input_tokens = first_int("input_tokens", "prompt_tokens", "promptTokenCount", "prompt_token_count", "promptTokens", "inputTokenCount")
    output_tokens = first_int("output_tokens", "completion_tokens", "candidatesTokenCount", "candidates_token_count", "completionTokens", "outputTokenCount")
    total_tokens = first_int("total_tokens", "totalTokenCount", "total_token_count", "totalTokens")
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens

    call_count = first_int("call_count")
    if call_count == 0:
        call_count = 1 if input_tokens or output_tokens or total_tokens else 0

    usage_available_value = mapping.get("usage_available")
    if usage_available_value is None:
        usage_available_value = mapping.get("usageAvailable")
    if usage_available_value is not None:
        if isinstance(usage_available_value, str):
            usage_available = usage_available_value.strip().lower() in {"true", "1", "yes"}
        else:
            usage_available = bool(usage_available_value)
    else:
        usage_available = bool(input_tokens or output_tokens or total_tokens)

    explicit_source = str(mapping.get("source") or "").strip().lower()
    if explicit_source in {"provider", "estimated", "unavailable"}:
        usage_source = explicit_source
    elif usage_available:
        usage_source = "provider"
    else:
        usage_source = "unavailable"

    return {
        "provider": str(mapping.get("provider") or provider),
        "model": str(mapping.get("model") or model),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "usage_available": usage_available,
        "source": usage_source,
        "call_count": call_count,
    }


def merge_llm_usage(existing: Any, agent_name: str, agent_usage: Any) -> dict[str, Any]:
    """Merge one agent's usage into the run-level usage summary."""
    result = dict(existing or {})
    by_agent = dict(result.get("by_agent") or {})

    usage = agent_usage if isinstance(agent_usage, dict) else normalize_llm_usage(agent_usage)
    usage = normalize_llm_usage(usage, provider=str(usage.get("provider") or "unknown"), model=str(usage.get("model") or ""))

    # A rerun or rework spends tokens again: add to the agent's earlier attempts, never replace them.
    earlier = by_agent.get(agent_name) or {}
    by_agent[agent_name] = {
        **usage,
        **{key: int(earlier.get(key) or 0) + int(usage.get(key) or 0)
           for key in ("input_tokens", "output_tokens", "total_tokens", "call_count")},
        "usage_available": bool(earlier.get("usage_available", True)) and bool(usage.get("usage_available", True)),
    }

    input_tokens = sum(int(item.get("input_tokens") or 0) for item in by_agent.values())
    output_tokens = sum(int(item.get("output_tokens") or 0) for item in by_agent.values())
    total_tokens = sum(int(item.get("total_tokens") or 0) for item in by_agent.values())
    call_count = sum(int(item.get("call_count") or 0) for item in by_agent.values())

    result.update({
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "call_count": call_count,
        "by_agent": by_agent,
    })
    return result
