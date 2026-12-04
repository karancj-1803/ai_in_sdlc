"""Copilot-style investigation loop.

search -> open real code -> follow calls -> conclude, with a hard step budget.
The final answer is *verified by the program*: evidence must point at lines the
agent actually opened, snippets are re-read from disk, the enclosing function is
computed from line ranges, and status/confidence are derived from what verified.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from .llm import LLMConfigError, build_llm, response_text
from .repo_index import STOP, RepoIndex
from .tools import MAX_READ_LINES, CodeTools

log = logging.getLogger("code_analysis_agent")

STATUSES = {"confirmed", "probable", "inconclusive", "no_code_change", "external_issue"}
MAX_PROMPT_CHARS = 30000

SYSTEM_PROMPT = """You are a senior engineer investigating a bug ticket in a legacy code repository (Classic ASP/VBScript, JavaScript, include files). Work like a careful code reviewer: search, open the real code, follow the calls, then conclude.

Reply on every turn with exactly ONE JSON object and nothing else:
{"thought": "<one short sentence>", "action": "<tool>", "args": {...}}
When you are ready to conclude:
{"action": "final", "answer": {...}}

TOOLS
- search_code {"query": "..."}      ranked functions and files (identifiers, error text, business terms)
- grep {"pattern": "regex", "file_glob": "optional, e.g. *.asp"}   regex search over the real source
- read_function {"function": "name or file::name"}   full source with line numbers, plus callers/callees
- read_lines {"file": "path", "start": 1, "end": 80}
- find_callers {"function": "..."}  /  find_callees {"function": "..."}
- list_includes {"file": "path"}    what a file includes and who includes it
- workspace_symbols {"query": "..."}  symbols indexed in ASP/INC/JS/XML files
- find_definition {"symbol": "..."} / find_references {"symbol": "..."}
- read_symbol {"symbol": "<file>::<scope>::<kind>::<name>"}
- list_entry_points {"file": "optional", "name": "optional"}
- trace_reachability {"function": "...", "max_depth": 8}
- impact {"function": "..."} / impact {"file": "..."}

RULES
1. Never conclude from search results alone. Open (read_function/read_lines) every location you cite.
2. Cite only line ranges you actually opened; anything else is discarded by the system.
3. For a user-visible symptom, follow the call chain from the entry point (page/handler) down to the defect.
4. Prefer the simplest mechanism that explains the symptom, and name the alternatives you rejected.
5. If the code does not explain the ticket, answer status "inconclusive". Never guess.
6. You have at most __MAX_STEPS__ tool calls.
7. Investigate in this order: symptom, entry point, triggering input/configuration, propagation, defect, consequence, alternatives, and validation.
8. Do not mark confirmed unless the entry-to-defect path is supported by opened source evidence and material alternatives are excluded.
__FIX_RULE__

FINAL ANSWER SCHEMA (all keys required)
{"status": "confirmed|probable|inconclusive|no_code_change|external_issue",
 "root_cause": "mechanism in plain language, naming file and function",
 "confidence": 0-100,
 "primary_location": {"file": "", "start_line": 0, "end_line": 0},
 "evidence": [{"file": "", "start_line": 0, "end_line": 0, "explanation": "why these lines matter"}],
 "call_chain": ["file::function", "..."],
 "affected_functions": ["file::function"],
 "affected_files": [""],
 "proposed_fix": {"strategy": "", "minimum_safe_change": "", "code_change": "corrected code or diff", "risks": [""]},
 "alternatives": [{"cause": "", "why_rejected": ""}],
 "impact": {"level": "low|medium|high|unknown", "affected_screens": [""], "notes": ""},
 "validation_steps": [""]}"""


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


def parse_json_object(text: str) -> Optional[Dict[str, Any]]:
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                esc = (ch == "\\") and not esc
                if ch == '"' and not esc:
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        value = json.loads(text[start:i + 1])
                        return value if isinstance(value, dict) else None
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    return None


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
def _verify_range(index: RepoIndex, tools: CodeTools, file: Any, start: Any, end: Any):
    resolved = index.resolve_file(str(file or ""))
    if not resolved:
        return None
    total = len(index.lines(resolved))
    s = max(1, _int(start, 1))
    e = min(total or s, max(s, _int(end, s)))
    if not tools.covers_direct_read(resolved, s, e):
        return None
    return resolved, s, e


def _names_location(location: Any) -> bool:
    return isinstance(location, dict) and bool(location.get("file"))


def finalize(answer: Dict[str, Any], index: RepoIndex, tools: CodeTools, propose_fix: bool) -> Dict[str, Any]:
    evidence: List[Dict[str, Any]] = []
    dropped = 0
    for item in answer.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        checked = _verify_range(index, tools, item.get("file"), item.get("start_line"), item.get("end_line"))
        if not checked:
            dropped += 1
            continue
        file, s, e = checked
        src = index.lines(file)
        evidence.append({
            "file": file, "start_line": s, "end_line": e,
            "function": index.function_at(file, s),
            "snippet": "\n".join(src[s - 1:min(e, s + 24)]),
            "explanation": str(item.get("explanation") or "").strip(),
        })

    primary = {}
    loc = answer.get("primary_location")
    if isinstance(loc, dict):
        checked = _verify_range(index, tools, loc.get("file"), loc.get("start_line"), loc.get("end_line"))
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
    files = [f for f in dict.fromkeys(index.resolve_file(f) for f in _strs(answer.get("affected_files"))) if f]
    for f in [primary.get("file")] + [e["file"] for e in evidence]:
        if f and f not in files:
            files.append(f)

    claimed = answer.get("status") if answer.get("status") in STATUSES else "inconclusive"
    conf = max(0, min(100, _int(answer.get("confidence"))))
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

    return {
        "status": status,
        "confidence": conf,
        "root_cause": root_cause,
        "primary_location": primary,
        "evidence": evidence,
        "dropped_evidence": dropped,
        "call_chain": chain,
        "affected_functions": functions,
        "affected_files": files,
        "proposed_fix": fix,
        "alternatives": alternatives,
        "impact": {"level": level if level in {"low", "medium", "high", "unknown"} else "unknown",
                   "affected_screens": _strs(impact.get("affected_screens")),
                   "notes": str(impact.get("notes") or "").strip()},
        "validation_steps": validation_steps,
        "code_change_required": bool(propose_fix and primary and status in ("confirmed", "probable")
                                     and (fix["code_change"] or fix["minimum_safe_change"])),
        "investigation_checklist": investigation_checklist,
        "evidence_strength": evidence_strength,
    }


# --------------------------------------------------------------------------
# the loop
# --------------------------------------------------------------------------
def _render_prompt(system: str, ticket: str, steps: List[Dict[str, str]], force_final: bool) -> str:
    parts = []
    for i, st in enumerate(steps):
        keep_full = i >= len(steps) - 3
        obs = st["observation"]
        if not keep_full and len(obs) > 500:
            obs = obs[:500] + "\n...[older output trimmed]"
        parts.append(f"STEP {i}: {st['call']}\nRESULT:\n{obs}")
    history = "\n\n".join(parts)
    while len(history) > MAX_PROMPT_CHARS and len(parts) > 1:
        parts.pop(1)
        history = "\n\n".join(parts)
    tail = ("Budget exhausted. Reply NOW with the final JSON object, using only code you have read."
            if force_final else "Reply with the next JSON object.")
    return f"{system}\n\nTICKET\n{ticket}\n\nINVESTIGATION SO FAR\n{history or '(nothing yet)'}\n\n{tail}"


def _fallback_answer(tools: CodeTools, reason: str) -> Dict[str, Any]:
    """No-LLM path: report the top-ranked function honestly as inconclusive."""
    answer: Dict[str, Any] = {"status": "inconclusive", "confidence": 20,
                              "root_cause": f"No LLM reasoning available ({reason}). Showing the top-ranked function only.",
                              "evidence": []}
    if tools.function_scores:
        fid = max(tools.function_scores, key=lambda f: tools.function_scores[f][0])
        tools.run("read_function", {"function": fid})
        meta = tools.index.function_index[fid]
        answer["evidence"] = [{"file": meta["file"], "start_line": meta["start_line"],
                               # read_function shows at most MAX_READ_LINES lines
                               "end_line": min(meta["end_line"], meta["start_line"] + MAX_READ_LINES - 1),
                               "explanation": "Highest retrieval score; not verified as the defect."}]
        answer["primary_location"] = dict(answer["evidence"][0])
    return answer

def _add_usage(usage, resp, prompt, raw):
    meta = getattr(resp, "usage_metadata", None) or {}
    if isinstance(meta, dict):
        i = int(meta.get("input_tokens") or meta.get("prompt_tokens") or meta.get("prompt_token_count") or 0)
        o = int(meta.get("output_tokens") or meta.get("completion_tokens") or meta.get("candidates_token_count") or 0)
    else:
        i = int(getattr(meta, "input_tokens", getattr(meta, "prompt_token_count", 0)) or 0)
        o = int(getattr(meta, "output_tokens", getattr(meta, "candidates_token_count", 0)) or 0)
    if i or o:
        usage["estimated"] = False
    else:
        i, o = len(prompt) // 4, len(raw) // 4
        usage["estimated"] = True
    usage["input"] += i
    usage["output"] += o
    usage["total"] += i + o

def investigate(ticket: Dict[str, str], index: RepoIndex, llm: Any = None, *, max_steps: int = 8,
                propose_fix: bool = True, seed_keywords: Optional[List[str]] = None) -> Dict[str, Any]:
    """Run the loop. ticket = {"summary": ..., "description": ..., "extra": ...}."""
    text = "\n".join(str(ticket.get(k) or "") for k in ("summary", "description", "extra")).strip()
    tools = CodeTools(index)
    errors: List[str] = []
    steps: List[Dict[str, str]] = []

    keywords = list(dict.fromkeys((seed_keywords or []) + extract_keywords(text)))[:30]
    steps.append({"call": f"search_code {json.dumps({'query': ' '.join(keywords)})}",
                  "observation": tools.run("search_code", {"query": " ".join(keywords)})})

    if llm is None:
        try:
            llm = build_llm()
        except LLMConfigError as exc:
            errors.append(str(exc))
            log.error("LLM unavailable: %s", exc)

    system = (SYSTEM_PROMPT.replace("__MAX_STEPS__", str(max_steps))
              .replace("__FIX_RULE__", "" if propose_fix else
                       "7. Do NOT propose code changes; leave proposed_fix strategy/code_change empty."))
    answer: Optional[Dict[str, Any]] = None
    tool_calls = parse_failures = 0
    last_call = ""
    asked_for_primary = False
    failure = "" if llm is not None else (errors[-1] if errors else "No model available.")

    usage = {"input" : 0, "output" : 0, "total" : 0 , "estimated" : False}
    while llm is not None and answer is None:
        force = tool_calls >= max_steps
        try:
            prompt = _render_prompt(system, text, steps, force)
            resp = llm.invoke(prompt)
            raw = response_text(resp)
            _add_usage(usage, resp, prompt, raw)
        except Exception as exc:  # noqa: BLE001 - reported, never silent
            failure = f"LLM call failed: {exc}"
            errors.append(failure)
            log.exception("LLM call failed")
            break
        action = parse_json_object(raw)
        if not action or "action" not in action:
            parse_failures += 1
            log.warning("Unparseable model reply (%d): %.200s", parse_failures, raw)
            if parse_failures > 2:
                failure = "Model kept returning non-JSON replies."
                errors.append(failure)
                break
            steps.append({"call": "(invalid reply)", "observation": "ERROR: reply was not one valid JSON object. Reply with ONE JSON object only."})
            continue
        if action["action"] == "final":
            if isinstance(action.get("answer"), dict):
                candidate_answer = action["answer"]
                candidate_evidence = candidate_answer.get("evidence") or []
                verified = any(
                    isinstance(item, dict)
                    and _verify_range(index, tools, item.get("file"), item.get("start_line"), item.get("end_line"))
                    for item in candidate_evidence
                )
                if not verified:
                    parse_failures += 1
                    steps.append({
                        "call": "(unverified final)",
                        "observation": "ERROR: Final answer has no evidence from a range you opened and read. Read source with read_lines/read_function, then provide a verified final answer.",
                    })
                    if parse_failures > 2:
                        errors.append("Model returned a final answer without verified source evidence.")
                        break
                    continue
                location = candidate_answer.get("primary_location")
                if (_names_location(location) and not asked_for_primary and not force
                        and not _verify_range(index, tools, location.get("file"),
                                              location.get("start_line"), location.get("end_line"))):
                    asked_for_primary = True
                    steps.append({
                        "call": "(unread primary_location)",
                        "observation": "ERROR: primary_location covers lines you have not read. Read that exact range, then submit the final answer again.",
                    })
                    continue
                answer = candidate_answer
            else:
                failure = "Final reply had no 'answer' object."
                errors.append(failure)
                break
            continue
        if force:
            steps.append({"call": "(over budget)", "observation": "Budget exhausted: reply with action final."})
            parse_failures += 1
            if parse_failures > 2:
                break
            continue
        call = f"{action['action']} {json.dumps(action.get('args') or {}, sort_keys=True)}"
        tool_calls += 1
        if call == last_call:
            steps.append({"call": call, "observation": "You already ran exactly this call. Choose a different action or finish."})
            continue
        last_call = call
        steps.append({"call": call, "observation": tools.run(action["action"], action.get("args") or {})})

    if answer is None:
        answer = _fallback_answer(tools, errors[-1] if errors else "loop ended without a final answer")
    result = finalize({} if failure else answer, index, tools, propose_fix)
    if failure:  # the investigation did not finish, so it names no place and no fix
        result.update({"status": "analysis_failed", "root_cause": failure})
    result.update({
        "keywords": keywords,
        "steps_used": tool_calls,
        "tool_log": tools.log,
        "errors": errors,
        "candidates": {
            "files": sorted(({"file": f, "score": s} for f, s in tools.file_scores.items()),
                            key=lambda d: -d["score"]),
            "functions": sorted(({"function": f, "file": v[1], "score": v[0]}
                                 for f, v in tools.function_scores.items()), key=lambda d: -d["score"]),
        },
        "token_usage" : usage
    })
    return result
