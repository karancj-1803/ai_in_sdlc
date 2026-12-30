"""Placeholders allowed in an STP plan, shared by STP preparation (validation) and STP execution (expansion).

Date placeholders are resolved from the local date at run time:
  ${TODAY}  ${YESTERDAY}  ${TOMORROW}  ${TODAY_PLUS_<days>}  ${TODAY_MINUS_<days>}
Each also accepts a trailing _YYYY_MM_DD, for example ${TODAY_YYYY_MM_DD}.
Secrets are limited to the names in SECRET_PLACEHOLDERS (plus STP_ALLOWED_ENV in the executor).
"""
from __future__ import annotations

import datetime
import re
from typing import Any, Iterable

SECRET_PLACEHOLDERS = ("APP_USERNAME", "APP_PASSWORD")
RUN_ID_PLACEHOLDER = "RUN_ID"  # replaced with a short unique id for the run, so created records never collide

_PLACEHOLDER = re.compile(r"\$\{(\w+)\}")
_DATE_NAME = re.compile(r"^(TODAY|YESTERDAY|TOMORROW)(?:_YYYY_MM_DD)?$")
_DATE_OFFSET = re.compile(r"^TODAY_(PLUS|MINUS)_(\d{1,4})(?:_YYYY_MM_DD)?$")


def expand_run_id(value: Any, run_id: str) -> Any:
    """Replace ${RUN_ID} in any nested plan value with this run's unique id."""
    if isinstance(value, str):
        return value.replace("${" + RUN_ID_PLACEHOLDER + "}", run_id)
    if isinstance(value, dict):
        return {k: expand_run_id(v, run_id) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_run_id(v, run_id) for v in value]
    return value


def date_placeholder(name: str) -> str | None:
    """Value of a built-in date placeholder (YYYY-MM-DD, local date), or None for any other name."""
    today = datetime.date.today()
    match = _DATE_NAME.match(name)
    if match:
        offset = {"TODAY": 0, "YESTERDAY": -1, "TOMORROW": 1}[match.group(1)]
        return (today + datetime.timedelta(days=offset)).isoformat()
    match = _DATE_OFFSET.match(name)
    if match:
        days = int(match.group(2)) * (1 if match.group(1) == "PLUS" else -1)
        return (today + datetime.timedelta(days=days)).isoformat()
    return None


def expand_dates(value: Any) -> Any:
    """Replace only the built-in date placeholders."""
    if isinstance(value, str):
        return _PLACEHOLDER.sub(lambda m: date_placeholder(m.group(1)) or m.group(0), value)
    return value


def has_secret_placeholder(value: Any) -> bool:
    """True when a value holds a ${NAME} that is not a date placeholder, so it must not be shown."""
    return any(date_placeholder(name) is None and name != RUN_ID_PLACEHOLDER for name in _PLACEHOLDER.findall(str(value)))


def unknown_placeholders(value: Any, allowed_names: Iterable[str] = SECRET_PLACEHOLDERS) -> list[str]:
    """Every ${NAME} inside a plan value (any nesting) that nothing will resolve, for plan validation."""
    allowed = set(allowed_names)
    found: list[str] = []
    if isinstance(value, str):
        for name in _PLACEHOLDER.findall(value):
            if date_placeholder(name) is None and name != RUN_ID_PLACEHOLDER and name not in allowed and name not in found:
                found.append(name)
    elif isinstance(value, dict):
        for item in value.values():
            found += [n for n in unknown_placeholders(item, allowed) if n not in found]
    elif isinstance(value, (list, tuple)):
        for item in value:
            found += [n for n in unknown_placeholders(item, allowed) if n not in found]
    return found
