"""LangGraph node: run_code_analysis(state) -> state update.

Same output contract as the original (CodeAnalysisOutput and the returned state
keys), but the report now comes from the verified investigation loop.
Env: BASE_ROOT_DIRECTORY, CODE_ANALYSIS_ARTIFACTS_FOLDER,
     CODE_ANALYSIS_MAX_TURNS (default 30), CODE_ANALYSIS_MAX_TOKENS (default 300000),
     CODE_ANALYSIS_PROPOSE_FIX (default true)
"""

from __future__ import annotations

import datetime
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.runs.events import publish_progress
from app.core.env_config import env_path

from .agent import investigate
from .artifact_manager import ensure_artifacts
from .llm import get_provider
from .repo_index import RepoIndex
from app.llm.usage import normalize_llm_usage

try:  # inside the real project
    from app.workflow.state import AgentState  # type: ignore
    from app.agents.rerun_context import rerun_prompt_context  # type: ignore
except Exception:  # standalone / tests
    AgentState = dict  # type: ignore

log = logging.getLogger("code_analysis_agent")

DEFAULT_ARTIFACTS_ROOT = Path(__file__).resolve().parent / "artifacts"
ATTACHMENTS_ROOT = Path(__file__).resolve().parents[2] / "attachments"
TEXT_ATTACHMENTS = {".txt", ".log", ".json", ".csv", ".xml", ".md"}
MAX_ATTACHMENTS, MAX_ATTACHMENT_CHARS, MAX_COMMENT_CHARS = 5, 3000, 4000

INVESTIGATION_STATUSES = {
    "analysis_failed",
    "confirmed",
    "probable",
    "inconclusive",
    "no_code_change",
    "external_issue",
}


class CandidateFile(BaseModel):
    file: str
    score: float = 0.0


class CandidateFunction(BaseModel):
    function: str
    file: str = ""
    score: float = 0.0


class LikelyFile(BaseModel):
    file: str
    line_range: str = ""
    score: float = 0.0
    reason: str = ""


class DependencyPathItem(BaseModel):
    source: str
    target: str
    relation: str


class RootCause(BaseModel):
    status: str = "inconclusive"
    file: str = ""
    function: str = ""
    line_range: str = ""
    reason: str = ""
    alternative_causes: List[str] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    file: str
    function: str = ""
    line_range: str
    snippet: str
    relationship: str = "DIRECT_CODE"
    reason: str
    confidence: float = 0.0


class ImpactAnalysis(BaseModel):
    impact_level: str = "unknown"
    affected_screens: List[str] = Field(default_factory=list)
    affected_files: List[str] = Field(default_factory=list)
    affected_functions: List[str] = Field(default_factory=list)
    affected_includes: List[str] = Field(default_factory=list)
    affected_javascript_files: List[str] = Field(default_factory=list)


class SingleProblemFile(BaseModel):
    file: str = ""
    line_range: str = ""
    function: str = ""
    snippet: str = ""
    code_fix_suggestion: str = ""


class FixItem(BaseModel):
    """One checked edit: old_code was found exactly once at these lines in the file on disk."""
    file: str
    start_line: int
    end_line: int
    old_code: str
    new_code: str
    why: str = ""
    syntax: str = "not checked"
    warnings: List[str] = Field(default_factory=list)


class CodeAnalysisOutput(BaseModel):
    ticket_id: str
    problem_summary: str = ""
    investigation_status: str = "inconclusive"
    code_change_required: bool = False
    keywords: List[str] = Field(default_factory=list)
    candidate_files: List[CandidateFile] = Field(default_factory=list)
    candidate_functions: List[CandidateFunction] = Field(default_factory=list)
    likely_files: List[LikelyFile] = Field(default_factory=list)
    dependency_path: List[DependencyPathItem] = Field(default_factory=list)
    root_cause: RootCause = Field(default_factory=RootCause)
    evidence: List[EvidenceItem] = Field(default_factory=list)
    impact_analysis: ImpactAnalysis = Field(default_factory=ImpactAnalysis)
    recommended_fix_strategy: str = ""
    minimum_safe_change: str = ""
    alternative_fix_strategies: List[str] = Field(default_factory=list)
    potential_risks: List[str] = Field(default_factory=list)
    single_problem_file: SingleProblemFile = Field(default_factory=SingleProblemFile)
    fixes: List[FixItem] = Field(default_factory=list)
    # {file, start_line, end_line, why, new_code, problem}: places whose edit failed the check.
    rejected_fixes: List[Dict[str, Any]] = Field(default_factory=list)
    review: Dict[str, Any] = Field(default_factory=lambda: {"verdict": "not_reviewed", "reasons": []})
    confidence: float = 0.0
    decision_reason: str = ""
    recommended_route: str = "stp_preparation"
    llm_provider: str = ""
    llm_usage: Dict[str, Any] = Field(default_factory=dict)

    # Backward-compatible fields used by the existing workflow contract.
    target_files: List[str] = Field(default_factory=list)
    impact_assessment: str = ""
    proposed_changes: List[str] = Field(default_factory=list)
    validation_steps: List[str] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)

    @field_validator("investigation_status")
    @classmethod
    def _status(cls, value: str) -> str:
        if value not in INVESTIGATION_STATUSES:
            raise ValueError(f"Unsupported investigation_status: {value}")
        return value

    @field_validator("confidence")
    @classmethod
    def _confidence(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        return round(value, 2)


# --------------------------------------------------------------------------
def _workspace_root(state: Optional[Dict[str, Any]] = None) -> Path:
    state = state or {}
    configured = (
        state.get("repo_root")
        or state.get("repository_root")
        or os.getenv("BASE_ROOT_DIRECTORY")
    )
    if configured:
        return Path(str(configured)).expanduser().resolve()
    return Path(__file__).resolve().parents[3]


def _project_name(workspace_root: Path) -> str:
    configured = os.getenv("PROJECT_NAME")
    if configured and configured.strip():
        name = configured.strip()
    else:
        name = workspace_root.name
        if name.lower() in {"root", "src", "source", "app", "main"}:
            name = workspace_root.parent.name or name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or "unknown_project"


def _artifact_folder(state: Optional[Dict[str, Any]] = None) -> Path:
    project_name = _project_name(_workspace_root(state))
    root = env_path("CODE_ANALYSIS_ARTIFACTS_FOLDER", DEFAULT_ARTIFACTS_ROOT)
    # Always a per-project subfolder: the indexer replaces its whole output folder.
    return (root / f"{project_name}_artifacts").resolve()


def _first(raw: Dict[str, Any], names: List[str]) -> str:
    for name in names:
        value = raw.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _range(start: int, end: int) -> str:
    return str(start) if start == end else f"{start}-{end}"


def _seed_keywords(
    summary: str, description: str, analysis: Dict[str, Any]
) -> List[str]:
    """Reuse the project's LLM IntentExtractor when present; never required."""
    try:
        from app.knowlegde_graph.intent_extractor import IntentExtractor  # type: ignore

        intent = IntentExtractor().extract(summary, description, analysis)
        merged: List[str] = []
        for key in (
            "keywords",
            "entities",
            "business_terms",
            "failure_modes",
            "concepts",
        ):
            merged.extend(
                str(v).strip().lower() for v in intent.get(key, []) if str(v).strip()
            )
        return list(dict.fromkeys(merged))[:30]
    except Exception as exc:  
        log.info("IntentExtractor not used (%s); using deterministic keywords.", exc)
        return []


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_text_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _format_jira_analysis_context(analysis: Dict[str, Any]) -> str:
    """Convert Jira analysis findings into labeled context for code investigation."""
    if not analysis:
        return ""

    issue = _as_dict(analysis.get("issue_summary"))
    evidence = _as_dict(analysis.get("evidence_analysis"))
    docs = _as_dict(analysis.get("documentation_insights"))
    root_cause = _as_dict(analysis.get("root_cause_analysis"))
    confidence = _as_dict(root_cause.get("confidence"))
    recommended = _as_dict(analysis.get("recommended_action"))
    verification = _as_dict(analysis.get("verification_plan"))
    decision = _as_dict(analysis.get("jira_decision"))

    sections: List[tuple[str, Any]] = [
        ("Reported problem", issue.get("reported_problem")),
        ("Affected area", issue.get("affected_area")),
        ("Business impact", issue.get("business_impact")),
        ("Actual output", issue.get("actual_output")),
        ("Expected output", issue.get("expected_output")),
        ("Symptoms", _as_text_list(evidence.get("symptoms"))),
        ("Errors", _as_text_list(evidence.get("errors"))),
        ("Observations", _as_text_list(evidence.get("observations"))),
        ("Missing information", _as_text_list(evidence.get("missing_information"))),
        ("Likely root cause (hypothesis)", root_cause.get("likely_root_cause")),
        ("Supporting evidence", _as_text_list(root_cause.get("supporting_evidence"))),
        ("Alternative hypotheses", _as_text_list(root_cause.get("alternative_hypotheses"))),
        ("Root-cause confidence", f"{confidence.get('confidence_level', '')}: {confidence.get('explanation', '')}".strip(" :")),
        ("Primary recommendation", recommended.get("primary_recommendation")),
        ("Alternative actions", _as_text_list(recommended.get("alternative_actions"))),
        ("Risks", _as_text_list(recommended.get("risks"))),
        ("Validation steps", _as_text_list(verification.get("validation_steps"))),
        ("Expected results", _as_text_list(verification.get("expected_results"))),
        ("Regression checks", _as_text_list(verification.get("regression_checks"))),
        ("Relevant documents", _as_text_list(docs.get("relevant_documents"))),
        ("Relevant pages", _as_text_list(docs.get("relevant_pages"))),
        ("Relevant sections", _as_text_list(docs.get("relevant_sections"))),
        ("Documentation findings", _as_text_list(docs.get("key_findings"))),
        ("Jira route decision", f"{decision.get('issue_scope', '')} / {decision.get('route', '')}: {decision.get('decision_reason', '')}".strip(" /:")),
    ]

    lines = ["JIRA ANALYSIS CONTEXT"]
    for label, value in sections:
        if isinstance(value, list):
            items = [str(item).strip() for item in value if str(item).strip()]
            if items:
                lines.append(f"{label}: " + " | ".join(items))
        elif isinstance(value, str) and value.strip():
            lines.append(f"{label}: {value.strip()}")
    return "\n".join(lines)


def _attachment_text(download_url: str) -> str:
    """Text of a downloaded attachment, only from inside the attachments folder."""
    if not download_url.startswith("/attachments/"):
        return ""
    root = ATTACHMENTS_ROOT.resolve()
    path = (root / download_url[len("/attachments/"):]).resolve()
    if root not in path.parents or path.suffix.lower() not in TEXT_ATTACHMENTS:
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:MAX_ATTACHMENT_CHARS]
    except OSError:
        return ""


def _ticket_activity(jira: Dict[str, Any]) -> str:
    """Comments and attachments as labeled text. Author names are left out."""
    lines: List[str] = []
    comments = [str(c.get("comment") or "").strip()
                for c in jira.get("Comments") or [] if isinstance(c, dict)]
    joined = "\n- ".join(c for c in comments if c)
    if joined:  # keep the newest when too long
        lines.append("JIRA COMMENTS\n- " + joined[-MAX_COMMENT_CHARS:])
    for item in (jira.get("Attachment") or [])[:MAX_ATTACHMENTS]:
        if not isinstance(item, dict):
            continue
        lines.append(f"ATTACHMENT: {item.get('filename') or 'unnamed'}")
        text = _attachment_text(str(item.get("download_url") or ""))
        if text:
            lines.append(text)
    return "\n".join(lines)


def _handoff_evidence(index: RepoIndex, primary: Dict[str, Any], evidence: List[Dict[str, Any]],
                      root_cause: str) -> List[Dict[str, Any]]:
    """Evidence with the primary location first, so every consumer reads the same place."""
    if not primary:
        return evidence
    file, start, end = primary["file"], primary["start_line"], primary["end_line"]
    same = [e for e in evidence
            if e["file"] == file and e["start_line"] <= end and start <= e["end_line"]]
    first = {
        **primary,
        "snippet": "\n".join(index.lines(file)[start - 1:min(end, start + 24)]),
        "explanation": same[0]["explanation"] if same else root_cause,
    }
    rest = [e for e in evidence
            if (e["file"], e["start_line"], e["end_line"]) != (file, start, end)]
    return [first] + rest


def build_report(state: Dict[str, Any], llm: Any = None) -> Dict[str, Any]:
    jira = state.get("jira_raw_data") or {}
    jira = jira if isinstance(jira, dict) else {}
    analysis = state.get("analysis_report") or {}
    analysis = analysis if isinstance(analysis, dict) else {}
    issue = analysis.get("issue_summary") or {}

    ticket_id = str(
        state.get("ticket_id") or _first(jira, ["Ticket Id", "ticket_id"]) or "UNKNOWN"
    )
    summary = (
        _first(jira, ["Summary", "summary", "Problem Summary", "problem_summary"])
        or str(issue.get("reported_problem") or "")
        or "No problem summary available."
    )
    description = _first(
        jira,
        [
            "Description",
            "description",
            "User Issue",
            "user_issue",
            "Error Messages",
            "error_messages",
        ],
    )
    jira_context = _format_jira_analysis_context(analysis)
    extra = "\n".join(part for part in (jira_context, _ticket_activity(jira)) if part)
    rerun_context = rerun_prompt_context(state, "code_analysis")
    if rerun_context:
        extra = "\n".join(part for part in (extra, rerun_context) if part)
    provider = get_provider()

    try:
        artifact_folder = _artifact_folder(state)
        lifecycle = ensure_artifacts(_workspace_root(state), artifact_folder)
        log.info("Code analysis artifacts %s: %s", lifecycle["action"], artifact_folder)
        publish_progress("Code Analysis Agent", "Indexing the repository.")
        index = RepoIndex.load(artifact_folder, _workspace_root(state))
        result = investigate(
            {"summary": summary, "description": description, "extra": extra},
            index,
            llm,
            max_turns=int(os.getenv("CODE_ANALYSIS_MAX_TURNS") or 30),
            max_tokens_total=int(os.getenv("CODE_ANALYSIS_MAX_TOKENS") or 300_000),
            propose_fix=os.getenv("CODE_ANALYSIS_PROPOSE_FIX", "true").lower()
            != "false",
            seed_keywords=_seed_keywords(summary, description, analysis),
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("Code analysis failed")
        return _failed_report(ticket_id, summary, str(exc))

    primary = result["primary_location"]
    fix = result["proposed_fix"]
    ev = _handoff_evidence(index, primary, result["evidence"], result["root_cause"])
    conf = result["confidence"] / 100.0

    deps: List[DependencyPathItem] = []
    chain = result["call_chain"]
    for a, b in zip(chain, chain[1:]):
        deps.append(DependencyPathItem(source=a, target=b, relation="calls"))
    if primary.get("file"):
        for target in index.dependency_index.get(primary["file"], [])[:8]:
            deps.append(
                DependencyPathItem(
                    source=primary["file"], target=target, relation="includes"
                )
            )
        for caller in index.reverse_dependency_index.get(primary["file"], [])[:8]:
            deps.append(
                DependencyPathItem(
                    source=caller, target=primary["file"], relation="includes"
                )
            )

    affected_files = result["affected_files"]
    included_by = list(index.reverse_dependency_index.get(primary.get("file", ""), []))[
        :15
    ]
    reason = (
        f"{result['status']}: {result['root_cause']}"
        if result["root_cause"]
        else f"{result['status']}: no root cause established."
    )

    report = CodeAnalysisOutput(
        ticket_id=ticket_id,
        problem_summary=summary,
        investigation_status=result["status"],
        code_change_required=result["code_change_required"],
        needs_code_change=result["code_change_required"],
        keywords=result["keywords"],
        candidate_files=[
            CandidateFile(**c) for c in result["candidates"]["files"][:5]
        ],
        candidate_functions=[
            CandidateFunction(**c) for c in result["candidates"]["functions"][:5]
        ],
        likely_files=[
            LikelyFile(
                file=e["file"],
                line_range=_range(e["start_line"], e["end_line"]),
                score=conf,
                reason=e["explanation"],
            )
            for e in ev[:10]
        ],
        dependency_path=deps[:30],
        root_cause=RootCause(
            status=result["status"],
            file=primary.get("file", ""),
            function=primary.get("function", ""),
            line_range=(
                _range(primary["start_line"], primary["end_line"]) if primary else ""
            ),
            reason=result["root_cause"],
            alternative_causes=[
                f"{a['cause']} - rejected: {a['why_rejected']}"
                for a in result["alternatives"]
            ],
        ),
        evidence=[
            EvidenceItem(
                file=e["file"],
                function=e["function"],
                line_range=_range(e["start_line"], e["end_line"]),
                snippet=e["snippet"],
                relationship="DIRECT_CODE",
                reason=e["explanation"],
                confidence=conf,
            )
            for e in ev
        ],
        impact_analysis=ImpactAnalysis(
            impact_level=result["impact"]["level"],
            affected_screens=result["impact"]["affected_screens"],
            affected_files=affected_files,
            affected_functions=result["affected_functions"],
            affected_includes=[
                f for f in included_by if f.lower().endswith((".inc", ".asp"))
            ],
            affected_javascript_files=[
                f for f in affected_files + included_by if f.lower().endswith(".js")
            ],
        ),
        recommended_fix_strategy=fix["strategy"],
        minimum_safe_change=fix["minimum_safe_change"],
        alternative_fix_strategies=[],
        potential_risks=fix["risks"] + [w for f in result["fixes"] for w in f.get("warnings", [])],
        fixes=[FixItem(**f) for f in result["fixes"]],
        rejected_fixes=result["rejected_fixes"],
        review=result["review"],
        single_problem_file=SingleProblemFile(
            file=primary.get("file", ""),
            line_range=(
                _range(primary["start_line"], primary["end_line"]) if primary else ""
            ),
            function=primary.get("function", ""),
            snippet=ev[0]["snippet"] if primary else "",
            # the checked edits win over the model's free text
            code_fix_suggestion="\n\n".join(f"{f['file']}:{f['start_line']}-{f['end_line']}\n{f['new_code']}"
                                            for f in result["fixes"]) or fix["code_change"],
        ),
        confidence=conf,
        decision_reason=reason,
        recommended_route=(
            "" if result["status"] == "analysis_failed"
            else "code_development" if result["code_change_required"] else "stp_preparation"
        ),
        llm_provider=provider,
        llm_usage={
            "provider": provider,
            "model": os.getenv("LLM_MODEL", ""),
            "input_tokens": int(result["token_usage"]["input"]),
            "output_tokens": int(result["token_usage"]["output"]),
            "total_tokens": int(result["token_usage"]["total"]),
            "usage_available": not bool(result["token_usage"]["estimated"]),
            "source": "estimated" if result["token_usage"]["estimated"] else "provider",
            "call_count": result["model_calls"] + result.get("review_calls", 0),
        },
        target_files=list(dict.fromkeys(e["file"] for e in ev)),
        impact_assessment=result["impact"]["notes"] or reason,
        proposed_changes=[
            s for s in (fix["strategy"], fix["minimum_safe_change"]) if s
        ],
        validation_steps=result["validation_steps"],
        notes=[
            f"Model calls: {result['model_calls']}; tool calls: {result['steps_used']}",
            "Entry path: " + (" -> ".join(result["entry_path"]) or "not stated"),
            f"Evidence verified: {len(ev)}; discarded (not read by the agent): {result['dropped_evidence']}",
            f"Tokens: in={result['token_usage']['input']} out={result['token_usage']['output']} total={result['token_usage']['total']}" + (" (estimated)" if result['token_usage']['estimated'] else ''),
            f"Evidence strength: {result.get('evidence_strength', 0)}/100",
            "Investigation checklist: " + ", ".join(
                f"{key}=true" if value is True else f"{key}=false"
                for key, value in result.get("investigation_checklist", {}).items()
                if key != "evidence_strength"
            ),
        ]
        + [f"Fix rejected: {p}" for p in result["fix_problems"]]
        + [f"Reviewer {result['review']['verdict']}: {r}" for r in result["review"]["reasons"]]
        + [f"ERROR: {e}" for e in result["errors"]],
    )
    return report.model_dump()


def _failed_report(ticket_id: str, summary: str, cause: str) -> Dict[str, Any]:
    reason = f"Code analysis could not be completed: {cause}"
    provider = get_provider()
    report = CodeAnalysisOutput(
        ticket_id=ticket_id,
        problem_summary=summary,
        investigation_status="analysis_failed",
        decision_reason=reason,
        impact_assessment=reason,
        recommended_route="",
        llm_provider=provider,
        llm_usage=normalize_llm_usage(provider=provider),
        notes=[f"ERROR: {cause}"],
    ).model_dump()
    report["needs_code_change"] = False
    return report


def run_code_analysis(state: AgentState, llm: Any = None) -> Dict[str, Any]:  # type: ignore[valid-type]
    jira = state.get("jira_raw_data") or {}
    ticket_id = state.get(
        "ticket_id", jira.get("Ticket Id", jira.get("ticket_id", "UNKNOWN"))
    )
    started = publish_progress("Code Analysis Agent", f"Investigating '{ticket_id}'.")
    try:
        report = build_report(state, llm)
        code_change = bool(report["code_change_required"])
        report["needs_code_change"] = code_change
        report["repo_root"] = str(_workspace_root(state))
        failed = report["investigation_status"] == "analysis_failed"
        # No next step after a failure: approving ends the run instead of testing "no change".
        route = None if failed else "code_development" if code_change else "stp_preparation"
        errors = [n for n in report["notes"] if n.startswith("ERROR")]
        return {
            "code_analysis_report": report,
            "needs_code_change": code_change,
            "route": route,
            "decision_reason": report["decision_reason"],
            "logs": [
                started,
                publish_progress(
                    "Code Analysis Agent",
                    f"Finished: status={report['investigation_status']} confidence={report['confidence']} "
                    f"code_change_required={code_change} evidence_items={len(report['evidence'])}"
                    + (f" errors={len(errors)}" if errors else "")),
            ],
            "current_step": "code_analysis",
            "completed_steps": [] if failed else ["code_analysis"],
            "step_outputs": {"code_analysis": report},
            "pending_approval": "code_analysis",
            "approval_next": route,
            "error": errors[0] if errors else None,
        }
    except Exception as exc:  # noqa: BLE001
        log.exception("run_code_analysis failed")
        message = f"Code analysis failed: {exc}"
        report = _failed_report(str(ticket_id), "", str(exc))
        report["repo_root"] = str(_workspace_root(state))
        return {
            "code_analysis_report": report,
            "needs_code_change": False,
            "route": None,
            "decision_reason": message,
            "logs": [started, publish_progress("Code Analysis Agent", f"Error: {message}")],
            "current_step": "code_analysis",
            "completed_steps": [],
            "step_outputs": {"code_analysis": report},
            "pending_approval": "code_analysis",
            "approval_next": None,
            "error": message,
        }


if __name__ == "__main__":
    import json
    state = {
        "ticket_id": "LMSC-101241",
        "jira_raw_data": {
            "Summary": "DIGI MOBILE ULD Breakdown Issue – PEN | Core Fix for Error Msg",
            "Description": """Mobile INC: INC11949909
Description: We have conducted on-site field testing at PEN to verify the ULD Breakdown function and have followed the instructions provided. However, the error still persists despite the validation and testing performed.
Import ULD-Check in by ULD
We have verified the ULD check-in process and confirmed that it is functioning as expected. At PEN station, ULDs are typically checked in to 99DUMMY. For testing at other locations, users have successfully performed the check-in process at import locations such as 1IHEA and 1ICAG.
Import ULD- ULD Breakdown 
At this stage user is unable to perform the ULD breakdown for master AWB as an error message appears during the process "Error!: There are no records Matching Your request".
The locations 99DUMMY, 1IHEA, 1ICAG, and Import Location could not be processed during the 2nd stage of the ULD breakdown, although the 1st stage was completed successfully.
All locations entered have been registered in LMS under the Terminal Structure. However, the system is still displaying the error message 'No records matching your request.' Kindly investigate and rectify the highlighted issue. Thank you.
Which Environment?: Production
What product does this Incident relate to?:Mobile
What screen or transaction are you using?:
DIGI MOBILE- ULD BREAKDOWN
What was the system response or error message?:There are no records Matching Your request
What is the AWB number?: nil"""
        },
    }
    out = run_code_analysis(state)
    from pprint import pprint
    with open(f'caa_result_{state["ticket_id"]}.txt' , 'w') as f:
        json.dump(out, f , indent=2)
    pprint(out['code_analysis_report'])
