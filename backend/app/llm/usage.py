"""Normalising and combining LLM token usage."""

from typing import Any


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
