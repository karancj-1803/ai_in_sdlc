"""The only place this app writes to Jira: the closure comment and the move to Fixed."""
import os
from typing import Any, Dict
from urllib.parse import quote

import requests

from app.agents.jira_ingestion import build_jira_auth, get_jira_auth_mode

TIMEOUT = 30


class JiraPublishError(RuntimeError):
    pass


def publish_closure(ticket_id: str, comment: str, run_ref: str, target_status: str | None,
                    session: Any = requests) -> Dict[str, Any]:
    """Post one comment per run (updating it on a retry), then move the ticket to target_status.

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
    issue_url = f"{domain}/rest/api/2/issue/{quote(ticket_id, safe='')}"

    def call(step: str, method: str, path: str, expected: int, **kwargs: Any) -> Any:
        try:
            response = getattr(session, method)(issue_url + path, auth=auth, headers=headers,
                                                timeout=TIMEOUT, **kwargs)
        except requests.RequestException as exc:
            raise JiraPublishError(f"Could not reach Jira while {step} ({type(exc).__name__}).") from exc
        if response.status_code != expected:
            raise JiraPublishError(f"Jira refused while {step} (HTTP {response.status_code}).")
        return response

    def read(step: str, path: str, **kwargs: Any) -> Dict[str, Any]:
        response = call(step, "get", path, 200, **kwargs)
        try:
            return response.json()
        except ValueError as exc:  # a sign-in or proxy page answered instead of Jira
            raise JiraPublishError(f"Jira sent an unreadable reply while {step}.") from exc

    marker = f"Run: {run_ref}"
    body = f"{comment}\n{marker}"
    recent = read("reading comments", "/comment",
                  params={"orderBy": "-created", "maxResults": 50}).get("comments") or []
    posted = next((item for item in recent if marker in str(item.get("body"))), None)
    if posted is None:
        call("posting the comment", "post", "/comment", 201, json={"body": body})
    elif str(posted.get("body")).replace("\r\n", "\n").strip() != body:
        # An earlier attempt posted it and the reviewer has since changed their notes.
        call("updating the comment", "put", f"/comment/{quote(str(posted.get('id')), safe='')}", 200,
             json={"body": body})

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
