import requests
import os
import shutil

from dotenv import load_dotenv
from requests.auth import HTTPBasicAuth
from typing import List, Dict, Any
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse

from app.graph.state import AgentState
from app.utils import normalize_llm_usage

load_dotenv()


def get_jira_auth_mode() -> str:
    raw_mode = (os.getenv("JIRA_AUTH_MODE") or "basic").strip().lower()
    aliases = {
        "cloud": "basic",
        "server": "bearer",
        "datacenter": "bearer",
        "dc": "bearer",
    }
    normalized_mode = aliases.get(raw_mode, raw_mode)
    if normalized_mode not in {"basic", "bearer"}:
        raise ValueError(
            "Unsupported Jira auth mode. Use 'basic' for Jira Cloud or 'bearer' for Jira Server/DC."
        )
    return normalized_mode


def build_jira_auth(email: str = "", token: str = "", auth_mode: str | None = None):
    mode = (auth_mode or get_jira_auth_mode()).strip().lower()
    aliases = {
        "cloud": "basic",
        "server": "bearer",
        "datacenter": "bearer",
        "dc": "bearer",
    }
    mode = aliases.get(mode, mode)
    headers = {"Accept": "application/json"}

    if mode == "basic":
        if not email or not token:
            raise ValueError("Jira basic auth requires JIRA_EMAIL and JIRA_TOKEN.")
        return HTTPBasicAuth(email, token), headers

    if mode == "bearer":
        if not token:
            raise ValueError("Jira bearer auth requires JIRA_TOKEN.")
        headers["Authorization"] = f"Bearer {token}"
        return None, headers

    raise ValueError(
        "Unsupported Jira auth mode. Use 'basic' for Jira Cloud or 'bearer' for Jira Server/DC."
    )


def _is_safe_attachment_url(file_path: str, jira_domain: str = "") -> bool:
    if not file_path:
        return False
    try:
        parsed = urlparse(file_path)
    except ValueError:
        return False

    if parsed.scheme.lower() not in {"https"}:
        return False
    if not parsed.netloc:
        return False
    if jira_domain:
        try:
            allowed = urlparse(jira_domain).netloc
        except ValueError:
            allowed = ""
        if allowed and parsed.netloc.lower() != allowed.lower():
            return False
    return True


def _sanitize_filename(filename: str) -> str:
    if not filename:
        return ""
    clean_name = os.path.basename(filename.replace("\\", "/"))
    clean_name = clean_name.strip()
    if not clean_name or clean_name in {".", ".."}:
        return ""
    invalid_chars = ["/", "\\", "*", "?", "<", ">", "|", ":"]
    for ch in invalid_chars:
        clean_name = clean_name.replace(ch, "_")
    return clean_name


def cleanup_ticket_attachments(root_dir: str | Path | None = None) -> int:
    """Remove all temporary attachment files before loading a new ticket."""
    attachments_root = Path(root_dir) if root_dir is not None else (Path(__file__).resolve().parents[1] / "attachments")
    attachments_root.mkdir(exist_ok=True, parents=True)

    removed = 0
    for entry in attachments_root.iterdir():
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def get_attachment_details(
    attachments: List[Dict[str, Any]],
    JIRA_EMAIL: str,
    JIRA_TOKEN: str,
    JIRA_DOMAIN: str = "",
    ticket_id: str = "",
    auth_mode: str | None = None,
) -> List[Dict[str, Any]]:
    new_attachments = []
    BASE_DIR = Path(__file__).resolve().parents[1]
    ROOT_ATTACHMENTS_DIR = BASE_DIR / "attachments"
    ROOT_ATTACHMENTS_DIR.mkdir(exist_ok=True)

    ticket_dir = (ROOT_ATTACHMENTS_DIR / str(ticket_id)).resolve()
    ticket_dir.mkdir(exist_ok=True, parents=True)
    effective_auth_mode = auth_mode or get_jira_auth_mode()

    for attachment in attachments:
        if not isinstance(attachment, dict):
            continue

        filename = _sanitize_filename(str(attachment.get("filename", "")))
        size = attachment.get("size")
        file_type = attachment.get("mimeType", "")
        file_path = attachment.get("content", "")

        if not filename or not _is_safe_attachment_url(str(file_path), JIRA_DOMAIN):
            continue

        try:
            auth_request, headers = build_jira_auth(JIRA_EMAIL, JIRA_TOKEN, effective_auth_mode)
            response = requests.get(
                file_path,
                auth=auth_request,
                headers=headers,
                timeout=10,
            )
        except requests.RequestException:
            continue

        if response.status_code != 200 or not response.content:
            continue

        safe_path = (ticket_dir / filename).resolve()
        attachment_root = ticket_dir.resolve()
        if attachment_root not in safe_path.parents and safe_path != attachment_root:
            continue

        try:
            with open(safe_path, "wb") as f:
                f.write(response.content)
        except OSError:
            continue

        relative_path = safe_path.relative_to(ROOT_ATTACHMENTS_DIR)
        download_url = f"/attachments/{relative_path.as_posix()}"
        new_attachments.append(
            {
                "filename": filename,
                "file_size": size,
                "file_type": file_type,
                "download_url": download_url,
                "content": download_url,
            }
        )
    return new_attachments

def get_full_description(content: List[Dict[str, Any]]) -> str:
    description = ''
    for paragraph in content or []:
        if not isinstance(paragraph, dict):
            continue
        description += paragraph
    return description


def get_full_comment(content: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    comments = []
    for comment in content or []:
        if not isinstance(comment, dict):
            continue
        temp_comment = ''
        author_name = comment.get('author', {}).get('displayName', 'Unknown User')
        temp_comment += str(comment.get("body", ""))
        comments.append({"author_name": author_name, 'comment': temp_comment})
    return comments


def get_ticket_details(
    ticket_id: str,
    JIRA_DOMAIN: str,
    JIRA_EMAIL: str,
    JIRA_TOKEN: str,
    auth_mode: str | None = None,
) -> Dict[str, Any]:
    effective_auth_mode = auth_mode or get_jira_auth_mode()
    if not JIRA_DOMAIN or not JIRA_TOKEN:
        raise ValueError("Jira configuration is incomplete. Check JIRA_DOMAIN and JIRA_TOKEN.")
    if effective_auth_mode == "basic" and not JIRA_EMAIL:
        raise ValueError("Jira basic auth requires JIRA_EMAIL.")

    url = f"{JIRA_DOMAIN}/rest/api/2/issue/{ticket_id}"
    auth_request, headers = build_jira_auth(JIRA_EMAIL, JIRA_TOKEN, effective_auth_mode)
    print("Befoe")
    print(url)
    print(auth_request, headers)
    response = requests.get(
        url,
        auth=auth_request,
        headers=headers,
    )
    if response.status_code != 200:
        raise ValueError(f"Jira API request main failed with status code {response.status_code}.")

    data = response.json()
    fields = data.get('fields', {})
    project_name = fields.get('project', {}).get('name', 'Unknown Project')
    issue_summary = fields.get('summary', '')
    description_content = fields.get('description', {})
    due_date = fields.get('duedate')
    priority = fields.get("priority", {}).get('name')
    issue_status = fields.get('status', {}).get('name', 'Unknown Status')
    issue_type = fields.get('issuetype', {}).get('name', 'Unknown Type')
    attachements = get_attachment_details(
        fields.get("attachment", []),
        JIRA_EMAIL,
        JIRA_TOKEN,
        JIRA_DOMAIN,
        ticket_id,
        auth_mode,
    )
    comments = get_full_comment(fields.get("comment", {}).get('comments', []))
    return {
        "Ticket Id": ticket_id,
        "Project": project_name,
        "Summary": issue_summary,
        "Description": description_content,
        "Status": issue_status,
        "Type": issue_type,
        "Priority": priority,
        "Due Date": due_date,
        "Attachment": attachements,
        "Comments": comments
    }

def run_jira_ingestion(state: AgentState):
    ticket_id = state.get("ticket_id")
    timestamp = datetime.now().strftime('%H:%M:%S')
    JIRA_EMAIL = os.getenv("JIRA_EMAIL")
    JIRA_TOKEN = os.getenv("JIRA_TOKEN")
    JIRA_DOMAIN = os.getenv("JIRA_DOMAIN")
    auth_mode = get_jira_auth_mode()
    new_logs: List[str] = [
        f"[{timestamp}] [Jira Ingestion Agent] Initiating Jira ticket retrieval for '{ticket_id}' using {auth_mode} auth.",
        f"[{timestamp}] [Jira Ingestion Agent] Environment check: JIRA_DOMAIN={'set' if JIRA_DOMAIN else 'missing'}, JIRA_EMAIL={'set' if JIRA_EMAIL else 'missing'}, JIRA_TOKEN={'set' if JIRA_TOKEN else 'missing'}.",
        f"[{timestamp}] [Jira Ingestion Agent] Preparing request for ticket '{ticket_id}' with auth mode '{auth_mode}'.",
    ]

    jira_data = None

    try:
        cleaned_count = cleanup_ticket_attachments()
        new_logs.append(
            f"[{timestamp}] [Jira Ingestion Agent] Cleared stale attachment storage before loading ticket '{ticket_id}' ({cleaned_count} item(s) removed)."
        )
        new_logs.append(f"[{timestamp}] [Jira Ingestion Agent] Calling Jira REST API for issue '{ticket_id}'.")
        jira_data = get_ticket_details(ticket_id, JIRA_DOMAIN, JIRA_EMAIL, JIRA_TOKEN, auth_mode)
        new_logs.append(
            f"[{timestamp}] [Jira Ingestion Agent] Jira REST call returned successfully for '{ticket_id}'. "
            f"Project={jira_data.get('Project', 'Unknown')}; Status={jira_data.get('Status', 'Unknown')}; "
            f"Type={jira_data.get('Type', 'Unknown')}; Priority={jira_data.get('Priority', 'Unknown')}."
        )
        new_logs.append(
            f"[{timestamp}] [Jira Ingestion Agent] Ticket payload summary: attachments={len(jira_data.get('Attachment', []))}, "
            f"comments={len(jira_data.get('Comments', []))}, summary='{str(jira_data.get('Summary', '')[:120])}'."
        )
        ingestion_usage = normalize_llm_usage()
        jira_data["llm_usage"] = ingestion_usage
        return {
            "jira_raw_data": jira_data,
            "llm_usage": ingestion_usage,
            "logs": new_logs,
            "current_step": "jira_ingestion",
            "completed_steps": ["jira_ingestion"],
            "step_outputs": {"jira_ingestion": jira_data},
            "pending_approval": "jira_ingestion",
            "approval_next": "jira_analysis",
            "error": None,
        }
    except Exception as e:
        friendly_error = "Ticket could not be found or is not accessible. Please check the Jira ticket ID and try again."
        new_logs.append(f"[{timestamp}] [Jira Ingestion Agent] Remote Jira API request failed ({str(e)}).")
        new_logs.append(
            f"[{timestamp}] [Jira Ingestion Agent] Request context: ticket_id='{ticket_id}', "
            f"domain={'set' if JIRA_DOMAIN else 'missing'}, email={'set' if JIRA_EMAIL else 'missing'}, token={'set' if JIRA_TOKEN else 'missing'}, mode='{auth_mode}'."
        )
        return {
            "jira_raw_data": None,
            "logs": new_logs,
            "current_step": "jira_ingestion",
            "completed_steps": [],
            "step_outputs": {"jira_ingestion": None},
            "pending_approval": None,
            "approval_next": None,
            "error": friendly_error,
        }
#