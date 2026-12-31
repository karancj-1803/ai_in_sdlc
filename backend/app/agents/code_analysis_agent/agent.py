"""Investigation loop using the model's native tool calls.

search -> open real code -> follow how it is reached -> submit_findings, within a
turn and token budget. The final answer is *verified by the program*: evidence
must point at lines the agent actually opened, snippets are re-read from disk, the
enclosing function is computed from line ranges, and status/confidence are derived
from what verified.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from pydantic import ValidationError

from app.runs.events import publish_progress
from app.llm.retry import call_with_retry
from .llm import LLMConfigError, build_llm, response_text
from .prompts import (NO_FIX_RULE, SYSTEM_PROMPT, TOOLS, Findings,
                      repository_map, ticket_message)
from .repo_index import STOP, RepoIndex
from .repo_tools import RepoTools
from .reviewer import review_findings
from .style_notes import precedence_notes
from .verify import check_fixes, merge_fixes, rejected_places
from app.core.env_config import env_int

log = logging.getLogger("code_analysis_agent")

STATUSES = {"confirmed", "probable", "inconclusive", "no_code_change", "external_issue"}
MAX_HISTORY_CHARS = env_int("CODE_ANALYSIS_MAX_HISTORY_CHARS", 120_000, 1000)
DROPPED = "[older result dropped to save space; call the tool again if you need it]"
BUDGET_NOTE = ("Budget exhausted. Call submit_findings NOW, using only code you have read. "
               "Other tools will not run.")


# --------------------------------------------------------------------------
# small utilities
# --------------------------------------------------------------------------
def extract_keywords(text: str, limit: int = 25) -> List[str]:
    """Deterministic seed terms: identifiers, quoted strings, then plain words."""
    found: List[str] = []
    for q in re.findall(r"[\"'`]([^\"'`\n]{3,40})[\"'`]", text):
        found.append(q.strip())
    for ident in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", text):
        if "_" in ident or re.search(r"[a-z][A-Z]", ident) or re.search(r"\d", ident):
            found.append(ident)
    for word in re.findall(r"[A-Za-z]{4,}", text.lower()):
        if word not in STOP:
            found.append(word)
    return list(dict.fromkeys(found))[:limit]


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _strs(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    return [str(v).strip() for v in value if str(v).strip()] if isinstance(value, (list, tuple)) else []


# --------------------------------------------------------------------------
# verification of the model's final answer
# --------------------------------------------------------------------------
def _verify_range(tools: RepoTools, file: Any, start: Any, end: Any):
    resolved = tools.resolve(str(file or ""))
    if not resolved:
        return None
    total = len(tools.lines(resolved) or [])
    s = max(1, _int(start, 1))
    e = min(total or s, max(s, _int(end, s)))
    if not tools.covers_direct_read(resolved, s, e):
        return None
    return resolved, s, e


def _names_location(location: Any) -> bool:
    return isinstance(location, dict) and bool(location.get("file"))


NOT_REVIEWED = {"verdict": "not_reviewed", "reasons": []}


def _score(*, evidence: bool, primary: bool, fixes: list, propose_fix: bool, chain: bool,
           verdict: str, read_anything: bool, no_defect: bool) -> int:
    """Confidence from what the program checked. The model's own number is not an input."""
    if no_defect:
        points = (30 if evidence else 0) + (20 if read_anything else 0) + (10 if chain else 0)
        return points + {"supported": 20, "unsure": 10}.get(verdict, 0)
    points = (30 if evidence else 0) + (15 if primary else 0) + (10 if chain else 0)
    if not propose_fix:
        points += 25
    elif fixes:
        points += 20 + (10 if all(f.get("syntax") == "ok" for f in fixes) else 5)
    return points + {"supported": 15, "unsure": 5}.get(verdict, 0)


def finalize(answer: Dict[str, Any], index: RepoIndex, tools: RepoTools, propose_fix: bool,
             review: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    review = review or NOT_REVIEWED
    spans: List[Dict[str, Any]] = []  # verified evidence, overlapping citations of one file merged
    dropped = 0
    for item in answer.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        checked = _verify_range(tools, item.get("file"), item.get("start_line"), item.get("end_line"))
        if not checked:
            dropped += 1
            continue
        file, s, e = checked
        note = str(item.get("explanation") or "").strip()
        # The model often cites the same code twice (a line, then the function around it).
        same = [m for m in spans if m["file"] == file and s <= m["end"] and m["start"] <= e]
        if not same:
            spans.append({"file": file, "start": s, "end": e, "notes": [note] if note else []})
            continue
        first = same[0]
        first["start"], first["end"] = min([s] + [m["start"] for m in same]), max([e] + [m["end"] for m in same])
        for m in same[1:]:  # the new span may bridge several earlier ones
            first["notes"] += [n for n in m["notes"] if n not in first["notes"]]
            spans.remove(m)
        if note and note not in first["notes"]:
            first["notes"].append(note)

    evidence: List[Dict[str, Any]] = []
    for m in spans:
        file, s, e = m["file"], m["start"], m["end"]
        src = tools.lines(file)
        evidence.append({
            "file": file, "start_line": s, "end_line": e,
            "function": index.function_at(file, s),
            "snippet": "\n".join(src[s - 1:min(e, s + 24)]),
            "explanation": " ".join(m["notes"]),
        })

    primary = {}
    loc = answer.get("primary_location")
    if isinstance(loc, dict):
        checked = _verify_range(tools, loc.get("file"), loc.get("start_line"), loc.get("end_line"))
        if checked:
            file, s, e = checked
            primary = {"file": file, "start_line": s, "end_line": e, "function": index.function_at(file, s)}
    # Evidence stands in only when the model named no location. A location it did
    # name but never read is left empty, never swapped for a different one.
    if not primary and evidence and not _names_location(loc):
        primary = {k: evidence[0][k] for k in ("file", "start_line", "end_line", "function")}

    def valid_ids(values: Any) -> List[str]:
        ids: List[str] = []
        for v in _strs(values):
            found = index.resolve_function(v)
            if len(found) == 1 and found[0] not in ids:
                ids.append(found[0])
        return ids

    chain = valid_ids(answer.get("call_chain"))
    functions = valid_ids(answer.get("affected_functions"))
    for fid in [primary.get("function")] + [e["function"] for e in evidence]:
        if fid and fid not in functions:
            functions.append(fid)
    files = [f for f in dict.fromkeys(tools.resolve(f) for f in _strs(answer.get("affected_files"))) if f]
    # A place whose edit failed the check still has to change, so it counts as affected.
    rejected = rejected_places(tools, answer.get("fixes") or []) if propose_fix else []
    for f in [primary.get("file")] + [e["file"] for e in evidence] + [r["file"] for r in rejected]:
        if f and f not in files:
            files.append(f)

    claimed = answer.get("status") if answer.get("status") in STATUSES else "inconclusive"
    fixes, fix_problems = check_fixes(tools, answer.get("fixes") or []) if propose_fix else ([], [])
    no_defect = claimed in ("no_code_change", "external_issue")
    conf = _score(evidence=bool(evidence), primary=bool(primary), fixes=fixes, propose_fix=propose_fix,
                  chain=bool(chain), verdict=review["verdict"], read_anything=bool(tools.read_ranges),
                  no_defect=no_defect)
    if rejected:  # some of the change is unchecked, so the finding cannot be "confirmed"
        conf = min(conf, 84)
    # A located defect with no checked fix is still a finding: Code Development writes the fix, and the
    # fixes here are only a recommendation (and its fallback), so their absence does not demote the finding.
    refuted = review["verdict"] == "refuted" and claimed in ("confirmed", "probable")
    if refuted:
        # The reviewer found a concrete reason it is wrong and the investigator did not answer it.
        claimed, conf = "inconclusive", min(conf, 39)
    if claimed in ("no_code_change", "external_issue"):
        status, conf = claimed, min(conf, 70 if evidence else 50)
    elif not evidence:
        status, conf = "inconclusive", min(conf, 25)
    else:
        if not primary:
            conf = min(conf, 80)
        status = "confirmed" if (conf >= 85 and primary) else "probable" if conf >= 40 else "inconclusive"

    fix = answer.get("proposed_fix") if isinstance(answer.get("proposed_fix"), dict) else {}
    fix = {
        "strategy": str(fix.get("strategy") or "").strip(),
        "minimum_safe_change": str(fix.get("minimum_safe_change") or "").strip(),
        "code_change": str(fix.get("code_change") or "").strip(),
        "risks": _strs(fix.get("risks")),
    }
    if not propose_fix:
        fix = {"strategy": "", "minimum_safe_change": "", "code_change": "", "risks": fix["risks"]}

    impact = answer.get("impact") if isinstance(answer.get("impact"), dict) else {}
    level = str(impact.get("level") or "unknown").lower()
    alternatives = [
        {"cause": str(a.get("cause") or "").strip(), "why_rejected": str(a.get("why_rejected") or "").strip()}
        for a in (answer.get("alternatives") or []) if isinstance(a, dict) and a.get("cause")
    ]
    evidence_strength = 0
    if evidence:
        evidence_strength += 25
    if primary:
        evidence_strength += 15
    if chain:
        evidence_strength += 20
    if alternatives:
        evidence_strength += 15
    if answer.get("validation_steps"):
        evidence_strength += 10
    if str(answer.get("root_cause") or "").strip():
        evidence_strength += 15
    evidence_strength = min(100, evidence_strength)

    investigation_checklist = {
        "symptom_identified": bool(str(answer.get("root_cause") or "").strip()),
        "entry_point_located": bool(chain or primary),
        "trigger_identified": bool(alternatives or evidence),
        "propagation_traced": bool(chain),
        "defect_verified": bool(primary and evidence),
        "consequence_verified": bool(answer.get("impact") and str(answer.get("impact", {}).get("notes") or "").strip()),
        "alternatives_examined": bool(alternatives),
        "validation_defined": bool(answer.get("validation_steps")),
        "evidence_strength": evidence_strength,
    }
    if status == "confirmed" and evidence_strength < 85:
        status = "probable" if conf >= 40 else "inconclusive"
    if refuted and status in ("confirmed", "probable"):
        status = "inconclusive"

    if not evidence:
        root_cause = "inconclusive: no source evidence was verified; the defect cannot be established from the available code reads."
        fix = {"strategy": "", "minimum_safe_change": "", "code_change": "", "risks": []}
        chain = []
        alternatives = []
        impact = {"level": "unknown", "affected_screens": [], "notes": "No source evidence was verified."}
        level = "unknown"
        validation_steps = []
        evidence_strength = 0
        investigation_checklist = {
            "symptom_identified": False,
            "entry_point_located": bool(primary),
            "trigger_identified": False,
            "propagation_traced": False,
            "defect_verified": False,
            "consequence_verified": False,
            "alternatives_examined": False,
            "validation_defined": False,
            "evidence_strength": 0,
        }
    else:
        root_cause = str(answer.get("root_cause") or "").strip()
        validation_steps = _strs(answer.get("validation_steps"))

    # A refuted finding is disputed, not disproved: the code still has to change. No edit survives as
    # checked, but every place is passed on so a change across several files is not cut down to one.
    disputed = bool(refuted and primary and evidence and propose_fix)
    accepted = status in ("confirmed", "probable")
    if disputed:
        rejected = [{"file": f["file"], "start_line": f["start_line"], "end_line": f["end_line"],
                     "why": f.get("why", ""), "new_code": f.get("new_code", ""),
                     "problem": "the independent reviewer did not accept the findings"}
                    for f in fixes] + rejected

    return {
        "status": status,
        "confidence": conf,
        "root_cause": root_cause,
        "primary_location": primary,
        "evidence": evidence,
        "dropped_evidence": dropped,
        "call_chain": chain,
        "entry_path": [f for f in (tools.resolve(p) for p in _strs(answer.get("entry_path"))) if f],
        "affected_functions": functions,
        "affected_files": files,
        "proposed_fix": fix,
        "alternatives": alternatives,
        "impact": {"level": level if level in {"low", "medium", "high", "unknown"} else "unknown",
                   "affected_screens": _strs(impact.get("affected_screens")),
                   "notes": str(impact.get("notes") or "").strip()},
        "validation_steps": validation_steps,
        "fixes": fixes if accepted else [],
        "fix_problems": fix_problems,
        # Places whose edit failed the check: Code Development still has to deal with them.
        "rejected_fixes": rejected if accepted or disputed else [],
        "review": {"verdict": review["verdict"], "reasons": list(review["reasons"])},
        # The problem is located and a change is needed; the fixes are optional recommendations.
        "code_change_required": bool(propose_fix and primary and (accepted or disputed)),
        "investigation_checklist": investigation_checklist,
        "evidence_strength": evidence_strength,
    }


# --------------------------------------------------------------------------
# the loop
# --------------------------------------------------------------------------
def _search_hints(index: RepoIndex, query: str, file_scores: dict, function_scores: dict) -> str:
    lines = []
    for hit in index.search(query)[:12]:
        if hit["kind"] == "function":
            function_scores[hit["id"]] = (max(function_scores.get(hit["id"], (0, ""))[0], hit["score"]),
                                          hit["file"])
            lines.append(f"[function] {hit['id']}  lines {hit['start_line']}-{hit['end_line']}")
        else:
            file_scores[hit["file"]] = max(file_scores.get(hit["file"], 0), hit["score"])
            lines.append(f"[file] {hit['file']}")
    return "\n".join(lines) or "No matches."


def _find_callers(index: RepoIndex, name: str) -> str:
    ids = index.resolve_function(name)
    if not ids:
        return f"No indexed function matching '{name}'. Use grep instead."
    return "\n".join(f"{i} <- " + (", ".join(index.function_callers.get(i, [])[:20]) or "no callers found")
                     for i in ids[:5])


def _problem(findings: Dict[str, Any], tools: RepoTools, primary_asked: bool,
             want_fix: bool = False) -> tuple:
    """Why submitted findings should be sent back: (kind, message), or ("", "")."""
    claims_no_defect = findings["status"] in ("no_code_change", "external_issue", "inconclusive")
    verified = any(_verify_range(tools, e["file"], e["start_line"], e["end_line"])
                   for e in findings["evidence"])
    if not verified and not (claims_no_defect and tools.read_ranges):
        return "evidence", ("ERROR: no evidence lies in lines you have read. "
                            "Read the source with read_file, then submit again.")
    location = findings["primary_location"]
    if (not primary_asked and _names_location(location)
            and not _verify_range(tools, location["file"], location["start_line"], location["end_line"])):
        return "primary", ("ERROR: primary_location covers lines you have not read. "
                           "Read that exact range, then submit again.")
    primary_read = _names_location(location) and _verify_range(
        tools, location["file"], location["start_line"], location["end_line"])
    # No point sending fixes back when the primary location will be dropped anyway.
    if want_fix and primary_read and findings["status"] in ("confirmed", "probable"):
        valid, problems = check_fixes(tools, findings["fixes"])
        if not findings["fixes"]:
            problems = ["no fixes were given: list each edit in fixes (file, start_line, end_line, old_code, new_code)."]
        if problems:
            kept = f" ({len(valid)} fix(es) were fine and are kept)" if valid else ""
            return "fix", "ERROR: fixes rejected" + kept + ":\n- " + "\n- ".join(problems) + "\nCorrect them and submit again."
    return "", ""


def _trim_history(messages: list) -> None:
    """Drop the oldest tool results whole, never part of one."""
    results = [i for i, m in enumerate(messages) if isinstance(m, ToolMessage)]
    size = sum(len(str(messages[i].content)) for i in results)
    for i in results[:-1]:
        if size <= MAX_HISTORY_CHARS:
            break
        old = messages[i]
        if len(str(old.content)) > len(DROPPED):
            size -= len(str(old.content)) - len(DROPPED)
            messages[i] = ToolMessage(content=DROPPED, tool_call_id=old.tool_call_id, name=old.name)


def _add_usage(usage: dict, response: Any, messages: list) -> None:
    meta = getattr(response, "usage_metadata", None) or {}
    i, o = int(meta.get("input_tokens") or 0), int(meta.get("output_tokens") or 0)
    if not (i or o):
        i = sum(len(str(m.content)) for m in messages) // 4
        calls = json.dumps(getattr(response, "tool_calls", []), default=str)
        o = (len(response_text(response)) + len(calls)) // 4
        usage["estimated"] = True
    usage["input"] += i
    usage["output"] += o
    usage["total"] += i + o


def describe_tool_call(name: str, args: Dict[str, Any]) -> str:
    """One run-log line for a tool the model asked for."""
    if name == "read_file" and args.get("path"):
        span = f" lines {args['start']}-{args['end']}" if args.get("start") and args.get("end") else ""
        return f"Reading {args['path']}{span}"
    if name == "search_index":
        return f"Searching the code for '{str(args.get('query') or '')[:80]}'"
    if name == "find_callers":
        return f"Looking for callers of {args.get('function') or ''}"
    return f"Running {name}"


def investigate(ticket: Dict[str, str], index: RepoIndex, llm: Any = None, *, max_turns: int = 30,
                max_tokens_total: int = 300_000, propose_fix: bool = True,
                seed_keywords: Optional[List[str]] = None, reviewer: Any = None) -> Dict[str, Any]:
    """Run the loop. ticket = {"summary": ..., "description": ..., "extra": ...}.

    Defect findings get an independent review by `reviewer` (a chat model). With no
    `reviewer` the investigating model reviews its own findings in a fresh
    conversation, but only when no model was injected; an injected `llm` alone is not reviewed.
    """
    text = "\n".join(str(ticket.get(k) or "") for k in ("summary", "description", "extra")).strip()
    tools = RepoTools(index.repo_root)
    errors: List[str] = []
    file_scores: Dict[str, float] = {}
    function_scores: Dict[str, tuple] = {}
    usage = {"input": 0, "output": 0, "total": 0, "estimated": False}
    keywords = list(dict.fromkeys((seed_keywords or []) + extract_keywords(text)))[:30]

    answer: Optional[Dict[str, Any]] = None
    failure = ""
    model_calls = tool_calls = silent = rejected = 0
    primary_asked = told_budget = fix_asked = reopened = False
    review_calls = 0
    first_fixes: List[Dict[str, Any]] = []  # fixes of a submission that was sent back
    review: Dict[str, Any] = NOT_REVIEWED
    reviewer_llm = reviewer

    model = None
    try:
        base = llm if llm is not None else build_llm()
        if reviewer_llm is None and llm is None:
            reviewer_llm = base
        model = base.bind_tools(TOOLS)
    except LLMConfigError as exc:
        failure = str(exc)
    except Exception as exc:  # noqa: BLE001 - reported, never silent
        failure = f"LLM call failed: {exc}"
    if failure:
        errors.append(failure)
        log.error("LLM unavailable: %s", failure)

    messages: list = []
    if model is not None:
        hints = _search_hints(index, " ".join(keywords), file_scores, function_scores)
        messages = [
            SystemMessage(content=SYSTEM_PROMPT + ("" if propose_fix else NO_FIX_RULE)),
            HumanMessage(content=ticket_message(text, repository_map(tools.files(), index), hints)),
        ]

    while model is not None and answer is None and not failure and model_calls < max_turns:
        if told_budget:
            break  # the forced turn did not produce findings
        force = model_calls >= max_turns - 1 or usage["total"] >= max_tokens_total
        if force:
            told_budget = True
            messages.append(HumanMessage(content=BUDGET_NOTE))
        _trim_history(messages)
        publish_progress("Code Analysis Agent", f"Asking the model (turn {model_calls + 1}).")
        try:
            response = call_with_retry(lambda _: model.invoke(messages), "CodeAnalysis", use_fallback=False)
        except Exception as exc:  # noqa: BLE001
            failure = f"LLM call failed: {exc}"
            errors.append(failure)
            log.exception("LLM call failed")
            break
        model_calls += 1
        _add_usage(usage, response, messages)
        messages.append(response)

        calls = list(getattr(response, "tool_calls", None) or [])
        broken = list(getattr(response, "invalid_tool_calls", None) or [])
        for item in broken:
            messages.append(ToolMessage(content="ERROR: the arguments were not valid JSON.",
                                        tool_call_id=item.get("id") or "", name=item.get("name") or ""))
        if not calls:
            silent += 1
            if silent > 2:
                failure = "Model kept replying without calling a tool."
                errors.append(failure)
            elif not broken:
                messages.append(HumanMessage(content="Call a tool. Finish with submit_findings."))
            continue
        silent = 0

        for item in calls:
            name, args = item.get("name", ""), item.get("args") or {}
            if name == "submit_findings":
                if len(calls) > 1:
                    result = "ERROR: look at the other results first, then call submit_findings on its own."
                else:
                    try:
                        findings = Findings.model_validate(args).model_dump()
                    except ValidationError as exc:
                        result = f"ERROR: invalid findings: {exc.errors(include_url=False, include_input=False)}"[:1500]
                    else:
                        kind, result = _problem(findings, tools, primary_asked or force,
                                                propose_fix and not fix_asked and not force)
                        primary_asked = primary_asked or kind == "primary"
                        fix_asked = fix_asked or kind == "fix"
                        rejected += kind == "evidence"
                        if kind == "fix":
                            first_fixes = findings["fixes"]
                        if not kind:
                            findings["fixes"] = merge_fixes(tools, first_fixes, findings["fixes"])
                            verdict = NOT_REVIEWED
                            if reviewer_llm is not None:
                                draft = finalize(findings, index, tools, propose_fix)
                                if draft["status"] in ("confirmed", "probable"):
                                    publish_progress("Code Analysis Agent", "An independent reviewer is checking the findings.")
                                    verdict, reply = review_findings(reviewer_llm, text, draft, tools)
                                    review_calls += 1
                                    if reply is not None:
                                        _add_usage(usage, reply, [])
                            can_reopen = not reopened and not force and model_calls < max_turns - 1
                            if verdict["verdict"] == "refuted" and can_reopen:
                                reopened = True
                                first_fixes = []  # the conclusion may change, so nothing carries over
                                result = ("NOT ACCEPTED: an independent reviewer, who saw only the ticket, "
                                          "the cited code and your edits, refuted these findings:\n- "
                                          + "\n- ".join(verdict["reasons"] or ["no reason given"])
                                          + "\nRe-open the investigation: read what you need, then submit again. "
                                            "Change your conclusion if the reviewer is right.")
                            else:
                                answer, result, review = findings, "Findings received.", verdict
            elif force:
                result = BUDGET_NOTE
            else:
                tool_calls += 1
                publish_progress("Code Analysis Agent", describe_tool_call(name, args))
                if name == "search_index":
                    result = _search_hints(index, str(args.get("query") or ""), file_scores, function_scores)
                elif name == "find_callers":
                    result = _find_callers(index, str(args.get("function") or ""))
                else:
                    result = tools.run(name, args)
                    if name == "read_file":  # what the model reads past: a style rule that never applies
                        result += precedence_notes(tools, args.get("path"))
            messages.append(ToolMessage(content=result, tool_call_id=item.get("id") or "", name=name))
        if rejected > 2:
            errors.append("Model returned findings without verified source evidence.")
            break

    if answer is None and not errors:
        errors.append(f"No findings were submitted within the budget ({model_calls} model calls).")

    result = finalize(answer or {}, index, tools, propose_fix, review)
    if failure:  # the investigation did not finish, so it names no place and no fix
        result.update({"status": "analysis_failed", "root_cause": failure})
    result.update({
        "keywords": keywords,
        "steps_used": tool_calls,
        "model_calls": model_calls,
        "review_calls": review_calls,
        "tool_log": tools.log,
        "errors": errors,
        "candidates": {
            "files": sorted(({"file": f, "score": s} for f, s in file_scores.items()),
                            key=lambda d: -d["score"]),
            "functions": sorted(({"function": f, "file": v[1], "score": v[0]}
                                 for f, v in function_scores.items()), key=lambda d: -d["score"]),
        },
        "token_usage": usage,
    })
    return result
