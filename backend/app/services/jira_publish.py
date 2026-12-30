"""The only place this app writes to Jira: the closure comment and the move to Fixed."""
import os
from typing import Any, Dict
from urllib.parse import quote

import requests

from app.agents.jira_ingestion.agent import build_jira_auth, get_jira_auth_mode

TIMEOUT = 30
RUN_REF_PROPERTY = "ai-in-sdlc.run-ref"


class JiraPublishError(RuntimeError):
    pass


def publish_closure(ticket_id: str, comment: str, run_ref: str, target_status: str | None,
                    session: Any = requests) -> Dict[str, Any]:
    """Post one comment per run and track it in Jira metadata, then move the ticket.

    A target_status of None leaves the status as it is.
    """
    domain = (os.getenv("JIRA_DOMAIN") or "").rstrip("/")
    if not domain:
        raise JiraPublishError("JIRA_DOMAIN is not configured.")
    try:
        auth, headers = build_jira_auth(os.getenv("JIRA_EMAIL", ""), os.getenv("JIRA_TOKEN", ""),
                                        get_jira_auth_mode())
    except ValueError as exc:
        raise JiraPublishError(str(exc)) from exc
    api_url = f"{domain}/rest/api/2"
    issue_url = f"{api_url}/issue/{quote(ticket_id, safe='')}"
    comment_url = f"{api_url}/comment"

    def call(step: str, method: str, path: str, expected: int | tuple[int, ...],
             base_url: str | None = None, **kwargs: Any) -> Any:
        try:
            response = getattr(session, method)((base_url or issue_url) + path, auth=auth, headers=headers,
                                                timeout=TIMEOUT, **kwargs)
        except requests.RequestException as exc:
            raise JiraPublishError(f"Could not reach Jira while {step} ({type(exc).__name__}).") from exc
        expected_statuses = (expected,) if isinstance(expected, int) else expected
        if response.status_code not in expected_statuses:
            raise JiraPublishError(f"Jira refused while {step} (HTTP {response.status_code}).")
        return response

    def read(step: str, path: str, **kwargs: Any) -> Dict[str, Any]:
        response = call(step, "get", path, 200, **kwargs)
        try:
            return response.json()
        except ValueError as exc:  # a sign-in or proxy page answered instead of Jira
            raise JiraPublishError(f"Jira sent an unreadable reply while {step}.") from exc

    body = comment
    recent = read("reading comments", "/comment",
                  params={"orderBy": "-created", "maxResults": 50}).get("comments") or []

    def comment_run_ref(item: Dict[str, Any]) -> str | None:
        properties = item.get("properties")
        if isinstance(properties, list):
            entry = next((prop for prop in properties
                          if isinstance(prop, dict) and prop.get("key") == RUN_REF_PROPERTY), None)
            if entry is not None:
                value = entry.get("value")
                return str(value.get("run_ref")) if isinstance(value, dict) and value.get("run_ref") else (
                    str(value) if value is not None else None
                )
            return None
        if isinstance(properties, dict):
            value = properties.get(RUN_REF_PROPERTY)
            if isinstance(value, dict):
                value = value.get("run_ref")
            return str(value) if value is not None else None

        comment_id = quote(str(item.get("id") or ""), safe="")
        if not comment_id:
            return None
        response = call(
            "reading comment retry metadata",
            "get",
            f"/{comment_id}/properties/{quote(RUN_REF_PROPERTY, safe='')}",
            (200, 404),
            base_url=comment_url,
        )
        if response.status_code == 404:
            return None
        try:
            metadata = response.json()
        except ValueError as exc:
            raise JiraPublishError("Jira sent unreadable comment retry metadata.") from exc
        if not isinstance(metadata, dict):
            raise JiraPublishError("Jira sent unreadable comment retry metadata.")
        value = metadata.get("value")
        if isinstance(value, dict):
            value = value.get("run_ref")
        return str(value) if value is not None else None

    posted = next(
        (
            item for item in recent
            if isinstance(item, dict)
            and (
                comment_run_ref(item) == run_ref
                or f"Run: {run_ref}" in str(item.get("body") or "")
            )
        ),
        None,
    )
    if posted is None:
        # Recover if Jira accepted the comment but its response was lost before metadata was saved.
        posted = next(
            (
                item for item in recent
                if isinstance(item, dict)
                and str(item.get("body") or "").replace("\r\n", "\n").strip() == body
                and comment_run_ref(item) is None
            ),
            None,
        )
    if posted is None:
        response = call("posting the comment", "post", "/comment", 201, json={"body": body})
        try:
            posted = response.json()
        except ValueError as exc:
            raise JiraPublishError("Jira posted the comment but did not return its ID for retry tracking.") from exc
        if not isinstance(posted, dict) or not posted.get("id"):
            raise JiraPublishError("Jira posted the comment but did not return its ID for retry tracking.")
    if comment_run_ref(posted) is None:
        comment_id = quote(str(posted.get("id") or ""), safe="")
        if comment_id:
            call(
                "saving comment retry metadata",
                "put",
                f"/{comment_id}/properties/{quote(RUN_REF_PROPERTY, safe='')}",
                (200, 201),
                base_url=comment_url,
                json={"key": RUN_REF_PROPERTY, "value": {"run_ref": run_ref}},
            )
    if posted is not None and posted in recent and str(posted.get("body") or "").replace("\r\n", "\n").strip() != body:
        # An earlier attempt posted it and the reviewer has since changed their notes.
        comment_id = quote(str(posted.get("id") or ""), safe="")
        call("updating the comment", "put", f"/comment/{comment_id}", 200, json={"body": body})

    fields = read("reading the status", "", params={"fields": "status"}).get("fields") or {}
    current = str((fields.get("status") or {}).get("name") or "")
    if target_status and current.casefold() != target_status.casefold():
        _move(call, read, current, target_status)
        current = target_status
    return {"comment": body, "status": current}


def _move(call: Any, read: Any, current: str, target: str) -> None:
    transitions = read("listing status moves", "/transitions").get("transitions") or []
    names = [str((item.get("to") or {}).get("name") or item.get("name") or "") for item in transitions]
    wanted = target.casefold()
    match = next((item for item, name in zip(transitions, names) if name.casefold() == wanted), None)
    match = match or next((item for item in transitions if str(item.get("name")).casefold() == wanted), None)
    if match is None:
        raise JiraPublishError(f"Comment posted, but Jira has no move to '{target}' from '{current}'. "
                               f"Available: {', '.join(names) or 'none'}.")
    call("changing the status", "post", "/transitions", 204, json={"transition": {"id": match["id"]}})
