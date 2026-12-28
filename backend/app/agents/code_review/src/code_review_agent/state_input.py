from __future__ import annotations

from typing import Any, Dict, List
from pathlib import Path
import os


def _as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


def _first_text(*values: Any) -> str:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def _parse_line_range(line_range: Any) -> tuple[int, int]:
    text = str(line_range or "").strip().replace("–", "-")
    if not text:
        return 0, 0

    parts = [part.strip() for part in text.split("-", 1)]
    try:
        if len(parts) == 1:
            value = int(parts[0])
            return value, value
        start = int(parts[0])
        end = int(parts[1])
        if end < start:
            return 0, 0
        return start, end
    except ValueError:
        return 0, 0


def build_state_review_payload(state: Dict[str, Any]) -> dict:
    """Normalize LangGraph AgentState into the Code Review ReviewInput payload."""
    jira = _as_dict(state.get("jira_raw_data"))
    analysis = _as_dict(state.get("analysis_report"))
    code_analysis = _as_dict(state.get("code_analysis_report"))
    code_patch = _as_dict(state.get("code_patch"))

    issue_summary = _as_dict(analysis.get("issue_summary"))
    evidence_analysis = _as_dict(analysis.get("evidence_analysis"))
    jira_root_cause = _as_dict(analysis.get("root_cause_analysis") or analysis.get("root_cause"))
    code_root_cause = _as_dict(code_analysis.get("root_cause") or code_analysis.get("rootCause"))
    recommended_action = _as_dict(
        analysis.get("recommended_action")
        or code_analysis.get("recommended_action")
        or code_analysis.get("recommendedAction")
    )
    verification_plan = _as_dict(analysis.get("verification_plan") or code_analysis.get("verification_plan"))
    documentation_insights = (
        _as_dict(analysis.get("documentation_insights"))
        if False
        else {}
    )
    impact_analysis = _as_dict(code_analysis.get("impact_analysis") or code_analysis.get("impactAnalysis"))

    ticket_id = _first_text(
        state.get("ticket_id"),
        jira.get("Ticket Id"),
        jira.get("ticket_id"),
        analysis.get("ticket_id"),
        code_analysis.get("ticket_id"),
        code_patch.get("ticket_id"),
    )
    summary = _first_text(
        issue_summary.get("reported_problem"),
        code_analysis.get("problem_summary"),
        code_analysis.get("summary"),
        jira.get("Summary"),
        jira.get("summary"),
    )

    observations = _as_list(evidence_analysis.get("observations"))
    description = _first_text(
        jira.get("Description"),
        jira.get("description"),
        analysis.get("description"),
        code_analysis.get("description"),
        "\n".join(str(item).strip() for item in observations if str(item).strip()),
    )

    expected_output = _first_text(
        issue_summary.get("expected_output"),
        jira.get("Expected Output"),
        jira.get("expected_output"),
        code_analysis.get("expected_behavior"),
        code_analysis.get("expected_output"),
    )
    actual_output = _first_text(
        issue_summary.get("actual_output"),
        jira.get("Actual Output"),
        jira.get("actual_output"),
        code_analysis.get("actual_behavior"),
        code_analysis.get("actual_output"),
    )
    affected_area = _first_text(
        issue_summary.get("affected_area"),
        code_analysis.get("affected_area"),
        code_analysis.get("impact_assessment"),
        code_analysis.get("problem_summary"),
    )

    if code_root_cause:
        root_cause = {
            "status": str(code_root_cause.get("status") or "").strip(),
            "file": str(code_root_cause.get("file") or "").strip(),
            "function": str(code_root_cause.get("function") or "").strip(),
            "line_range": str(code_root_cause.get("line_range") or code_root_cause.get("lineRange") or "").strip(),
            "reason": str(code_root_cause.get("reason") or "").strip(),
            "alternative_causes": _as_list(
                code_root_cause.get("alternative_causes")
                or code_root_cause.get("alternativeCauses")
            ),
        }
    else:
        confidence = _as_dict(jira_root_cause.get("confidence"))
        status = _first_text(
            confidence.get("confidence_level"),
            "probable" if jira_root_cause.get("likely_root_cause") else "",
        )
        root_cause = {
            "status": status,
            "file": "",
            "function": "",
            "line_range": "",
            "reason": _first_text(
                jira_root_cause.get("likely_root_cause"),
                jira_root_cause.get("reason"),
            ),
            "alternative_causes": _as_list(jira_root_cause.get("alternative_hypotheses")),
        }

    single_problem = _as_dict(
        code_analysis.get("single_problem_file")
        or code_analysis.get("singleProblemFile")
    )

    evidence: list[dict] = []
    for item in _as_list(code_analysis.get("evidence") or code_analysis.get("Evidence")):
        if isinstance(item, dict):
            evidence.append(dict(item))

    if not evidence:
        single_problem = _as_dict(
            code_analysis.get("single_problem_file")
            or code_analysis.get("singleProblemFile")
        )
        if single_problem:
            evidence.append({
                "file": str(single_problem.get("file") or root_cause.get("file") or "").strip(),
                "function": str(single_problem.get("function") or root_cause.get("function") or "").strip(),
                "line_range": str(single_problem.get("line_range") or single_problem.get("lineRange") or root_cause.get("line_range") or "").strip(),
                "snippet": str(single_problem.get("snippet") or "").strip(),
                "relationship": "DIRECT_CODE",
                "reason": str(single_problem.get("code_fix_suggestion") or root_cause.get("reason") or "").strip(),
                "confidence": float(code_analysis.get("confidence") or 0.0),
            })

    patch = _as_dict(code_patch.get("patch"))
    patch_changes = _as_list(patch.get("changes") or code_patch.get("changes"))

    patched_files = _as_list(code_patch.get("patched_files") or code_patch.get("patchedFiles"))

    regions: list[dict] = []

    file_changes: dict[str, dict[str, list[str]]] = {}
    for change in patch_changes:
        if not isinstance(change, dict):
            continue
        change_file = _first_text(
            change.get("file"),
            change.get("file_path"),
            change.get("filePath"),
        )
        old_code = str(change.get("old_code") or change.get("oldCode") or "")
        new_code = str(change.get("new_code") or change.get("newCode") or "")
        if not old_code and not new_code:
            continue

        if change_file:
            file_changes.setdefault(change_file, {"before": [], "after": []})
            if old_code:
                file_changes[change_file]["before"].append(old_code)
            if new_code:
                file_changes[change_file]["after"].append(new_code)

    if file_changes:
        file_entries = list(file_changes)
    elif patched_files:
        file_entries = []
        for entry in patched_files:
            if isinstance(entry, dict):
                file_name = _first_text(entry.get("file_path"), entry.get("file"))
                if file_name:
                    file_entries.append(file_name)
    else:
        file_entries = []

    if not file_entries:
        file_entries = [_first_text(
            root_cause.get("file"),
            code_analysis.get("single_problem_file", {}).get("file") if isinstance(code_analysis.get("single_problem_file"), dict) else "",
        )]

    for index, file_name in enumerate(file_entries):
        if not file_name:
            continue

        if file_name in file_changes:
            before_code = "\n".join(file_changes[file_name]["before"])
            after_code = "\n".join(file_changes[file_name]["after"])
        else:
            before_blocks: list[str] = []
            after_blocks: list[str] = []
            if index == 0:
                for change in patch_changes:
                    if not isinstance(change, dict):
                        continue
                    old_code = str(change.get("old_code") or change.get("oldCode") or "")
                    new_code = str(change.get("new_code") or change.get("newCode") or "")
                    if old_code:
                        before_blocks.append(old_code)
                    if new_code:
                        after_blocks.append(new_code)
            before_code = "\n".join(before_blocks)
            after_code = "\n".join(after_blocks)

        patch_text = ""
        if index < len(patched_files):
            entry = patched_files[index]
            if isinstance(entry, dict):
                patch_text = str(entry.get("diff") or entry.get("patch") or "")

        matching_likely: dict[str, Any] = {}
        for candidate in _as_list(code_analysis.get("likely_files") or code_analysis.get("likelyFiles")):
            if isinstance(candidate, dict) and str(candidate.get("file") or "").strip() == file_name:
                matching_likely = candidate
                break

        single_problem = _as_dict(
            code_analysis.get("single_problem_file")
            or code_analysis.get("singleProblemFile")
        )
        line_range = str(
            matching_likely.get("line_range")
            or matching_likely.get("lineRange")
            or root_cause.get("line_range")
            or root_cause.get("lineRange")
            or single_problem.get("line_range")
            or single_problem.get("lineRange")
            or ""
        )
        line_start, line_end = _parse_line_range(line_range)

        regions.append({
            "file": file_name,
            "function": str(
                matching_likely.get("function")
                or root_cause.get("function")
                or single_problem.get("function")
                or ""
            ).strip(),
            "lineStart": line_start,
            "lineEnd": line_end,
            "beforeCode": before_code,
            "afterCode": after_code,
            "patch": patch_text,
            "gitStatus": "M",
        })

    recommended_fix = _first_text(
        code_analysis.get("recommended_fix_strategy"),
        code_analysis.get("recommendedFixStrategy"),
        recommended_action.get("primary_recommendation"),
        single_problem.get("code_fix_suggestion"),
    )
    minimum_safe_change = _first_text(
        code_analysis.get("minimum_safe_change"),
        code_analysis.get("minimumSafeChange"),
        single_problem.get("minimum_safe_change"),
    )
    alternative_fixes = _as_list(
        code_analysis.get("alternative_fix_strategies")
        or code_analysis.get("alternativeFixStrategies")
        or recommended_action.get("alternative_actions")
    )
    risks = _as_list(
        code_analysis.get("potential_risks")
        or code_analysis.get("potentialRisks")
        or recommended_action.get("risks")
    )

    issue_type = _first_text(
        jira.get("Type"),
        jira.get("issue_type"),
        code_analysis.get("issue_type"),
    )
    priority = _first_text(jira.get("Priority"), jira.get("priority"))

    regions = [
        region for region in regions
        if str(region.get("file") or "").strip()
        and str(region.get("afterCode") or "").strip()
    ]

    primary_region = regions[0]

    recommended_action = _as_dict(analysis.get("recommended_action") or code_analysis.get("recommended_action"))

    return {
        "ticket": {
            "id": ticket_id,
            "summary": summary,
            "description": description,
            "expected_output": expected_output,
            "actual_output": actual_output,
            "affected_area": affected_area,
            "issueType": issue_type or None,
            "priority": priority or None,
        },
        "root_cause": root_cause,
        "evidence": evidence,
        "recommended_fix_strategy": recommended_fix,
        "minimum_safe_change": minimum_safe_change,
        "alternative_fix_strategies": alternative_fixes,
        "potential_risks": risks,
        "verification_plan": verification_plan,
        "impact_analysis": impact_analysis,
        "documentation_insights": documentation_insights,
        "evidence_analysis": evidence_analysis,
        "codingStandardsProfile": "classic-asp-team",
        "changedRegion": primary_region,
        "changedRegions": regions,
    }


def build_multi_file_state_review_payload(state: Dict[str, Any]) -> dict:
    """Map Code Development's file-aware patches into one ReviewInput with changedRegions."""
    jira = _as_dict(state.get("jira_raw_data"))
    analysis = _as_dict(state.get("analysis_report"))
    code_analysis = _as_dict(state.get("code_analysis_report"))
    code_patch = _as_dict(state.get("code_patch"))
    if code_patch.get("patch_applied") is not True:
        raise ValueError("Code Review requires the approved Code Development patch to be applied.")

    repo_root = _resolve_repo_root(state, code_analysis, code_patch)
    patched_files = _as_list(code_patch.get("patched_files") or code_patch.get("patchedFiles"))
    if not patched_files:
        raise ValueError("Code Review requires at least one patched file in workflow state.")
    for index, entry in enumerate(patched_files):
        if not isinstance(entry, dict):
            raise ValueError(f"Patched file entry {index + 1} is invalid.")
        if not _first_text(entry.get("file_path"), entry.get("file"), entry.get("filePath")):
            raise ValueError(f"Patched file entry {index + 1} has no file path.")

    issue_summary = _as_dict(analysis.get("issue_summary"))
    evidence_analysis = _as_dict(analysis.get("evidence_analysis"))

    ticket_id = _first_text(
        state.get("ticket_id"), jira.get("Ticket Id"), jira.get("ticket_id"),
        analysis.get("ticket_id"), code_analysis.get("ticket_id"), code_patch.get("ticket_id"),
    )
    summary = _first_text(issue_summary.get("reported_problem"), code_analysis.get("problem_summary"),
                          code_analysis.get("summary"), jira.get("Summary"), jira.get("summary"))
    description = _first_text(jira.get("Description"), jira.get("description"), analysis.get("description"),
                              code_analysis.get("description"),
                              "\n".join(str(v).strip() for v in _as_list(evidence_analysis.get("observations"))
                                         if str(v).strip()))

    expected_output = _first_text(issue_summary.get("expected_output"), jira.get("Expected Output"),
                                  jira.get("expected_output"), code_analysis.get("expected_behavior"),
                                  code_analysis.get("expected_output"))
    actual_output = _first_text(issue_summary.get("actual_output"), jira.get("Actual Output"),
                                jira.get("actual_output"), code_analysis.get("actual_behavior"),
                                code_analysis.get("actual_output"))
    affected_area = _first_text(issue_summary.get("affected_area"), code_analysis.get("affected_area"),
                                code_analysis.get("impact_assessment"), code_analysis.get("problem_summary"))

    root_cause = _as_dict(code_analysis.get("root_cause") or code_analysis.get("rootCause") or {})
    if not root_cause:
        jira_root_cause = _as_dict(analysis.get("root_cause_analysis") or analysis.get("root_cause"))
        confidence = _as_dict(jira_root_cause.get("confidence"))
        root_cause = {
            "status": _first_text(confidence.get("confidence_level"), "probable" if jira_root_cause.get("likely_root_cause") else ""),
            "file": "",
            "function": "",
            "line_range": "",
            "reason": _first_text(jira_root_cause.get("likely_root_cause"), jira_root_cause.get("reason")),
            "alternative_causes": _as_list(jira_root_cause.get("alternative_hypotheses")),
        }

    evidence: list[dict] = []
    for item in _as_list(code_analysis.get("evidence") or code_analysis.get("Evidence")):
        if isinstance(item, dict):
            evidence.append(dict(item))

    single_problem = _as_dict(code_analysis.get("single_problem_file") or code_analysis.get("singleProblemFile"))

    fixes_by_file: Dict[str, list[dict]] = {}
    for fix in _as_list(code_analysis.get("fixes") or code_analysis.get("Fixes")):
        if not isinstance(fix, dict):
            continue
        file_name = _first_text(fix.get("file"), fix.get("file_path"), fix.get("filePath"))
        if file_name:
            fixes_by_file.setdefault(file_name, []).append(fix)

    likely_by_file: Dict[str, dict] = {}
    for candidate in _as_list(code_analysis.get("likely_files") or code_analysis.get("likelyFiles")):
        if isinstance(candidate, dict) and candidate.get("file"):
            likely_by_file[str(candidate["file"])] = candidate

    diff_by_file: Dict[str, str] = {}
    for entry in patched_files:
        file_name = _first_text(entry.get("file_path"), entry.get("file"), entry.get("filePath"))
        if file_name:
            diff_by_file[file_name] = str(entry.get("diff") or entry.get("patch") or "")

    regions: list[dict] = []
    seen_files: set[str] = set()

    for entry in _as_list(code_patch.get("patches") or code_patch.get("Patches") or []):
        if not isinstance(entry, dict):
            raise ValueError("Code Review found an invalid per-file patch entry.")
        file_name = _first_text(entry.get("file_path"), entry.get("file"), entry.get("filePath"))
        if not file_name:
            raise ValueError("Code Review found a per-file patch without a file path.")

        patch = _as_dict(entry.get("patch") or entry.get("Patch"))
        before_blocks: list[str] = []
        for change in _as_list(patch.get("changes") or entry.get("changes")):
            if not isinstance(change, dict):
                continue
            old_code = str(change.get("old_code") or change.get("oldCode") or "")
            if old_code:
                before_blocks.append(old_code)

        file_fixes = fixes_by_file.get(file_name, [])
        if not file_fixes:
            file_fixes = [_find_file_dict(_as_list(code_analysis.get("fixes") or code_analysis.get("Fixes")), file_name)]
            file_fixes = [item for item in file_fixes if item]
        line_range = ""
        function = ""
        if file_fixes:
            first_fix = file_fixes[0]
            line_range = f"{first_fix.get('start_line', 0)}-{first_fix.get('end_line', 0)}"
            function = str(first_fix.get("function") or "")
        else:
            likely = likely_by_file.get(file_name, {})
            if not likely:
                likely = _find_file_dict(_as_list(code_analysis.get("likely_files") or code_analysis.get("likelyFiles")), file_name)
            line_range = str(likely.get("line_range") or likely.get("lineRange") or "")
            function = str(likely.get("function") or "")
        if not function and _same_file(file_name, str(root_cause.get("file") or "")):
            function = str(root_cause.get("function") or single_problem.get("function") or "")

        after_code, review_file = _read_applied_source(file_name, repo_root)

        line_start, line_end = _parse_line_range(line_range)
        regions.append({
            "file": review_file,
            "function": function,
            "lineStart": line_start,
            "lineEnd": line_end,
            "beforeCode": "\n".join(before_blocks),
            "afterCode": after_code,
            "patch": _diff_for_file(diff_by_file, file_name),
            "gitStatus": "M",
        })
        seen_files.add(file_name)

    # Compatibility for older single-patch state reports.
    if not regions:
        patch = _as_dict(code_patch.get("patch") or code_patch.get("Patch"))
        changes = _as_list(patch.get("changes") or code_patch.get("changes"))
        before_code = "\n".join(str(c.get("old_code") or c.get("oldCode") or "") for c in changes if isinstance(c, dict))
        target_file = _first_text(
            patched_files[0].get("file_path"),
            patched_files[0].get("file"),
            patched_files[0].get("filePath"),
        )
        after_code, review_file = _read_applied_source(target_file, repo_root)

        line_range = str(root_cause.get("line_range") or root_cause.get("lineRange") or single_problem.get("line_range") or "")
        line_start, line_end = _parse_line_range(line_range)
        regions.append({
            "file": review_file,
            "function": str(root_cause.get("function") or single_problem.get("function") or ""),
            "lineStart": line_start,
            "lineEnd": line_end,
            "beforeCode": before_code,
            "afterCode": after_code,
            "patch": _diff_for_file(diff_by_file, target_file),
            "gitStatus": "M",
        })

    # Do not lose a patched file that lacks a patch entry.
    for entry in patched_files:
        file_name = _first_text(entry.get("file_path"), entry.get("file"), entry.get("filePath"))
        if any(_same_file(file_name, seen) for seen in seen_files):
            continue
        file_fixes = fixes_by_file.get(file_name, [])
        line_range = ""
        if file_fixes:
            line_range = f"{file_fixes[0].get('start_line', 0)}-{file_fixes[0].get('end_line', 0)}"
        line_start, line_end = _parse_line_range(line_range)
        full_source, resolved_file = _read_applied_source(file_name, repo_root)
        regions.append({
            "file": resolved_file,
            "function": str(root_cause.get("function") or "") if _same_file(file_name, str(root_cause.get("file") or "")) else "",
            "lineStart": line_start,
            "lineEnd": line_end,
            "beforeCode": "",
            "afterCode": full_source,
            "patch": _diff_for_file(diff_by_file, file_name),
            "gitStatus": "M",
        })

    if not regions:
        raise ValueError("Code Review could not load any complete patched source files.")

    primary_region = regions[0] if regions else {
        "file": "", "lineStart": 0, "lineEnd": 0,
        "beforeCode": "", "afterCode": "", "patch": "",
    }

    recommended_action = _as_dict(analysis.get("recommended_action") or code_analysis.get("recommended_action"))
    remaining_fixes = _as_list(code_patch.get("remaining_fixes"))

    return {
        "ticket": {
            "id": ticket_id,
            "summary": summary,
            "description": description,
            "expected_output": expected_output,
            "actual_output": actual_output,
            "affected_area": affected_area,
            "issueType": _first_text(jira.get("Type"), jira.get("issue_type"), code_analysis.get("issue_type")) or None,
            "priority": _first_text(jira.get("Priority"), jira.get("priority")) or None,
        },
        "root_cause": root_cause,
        "evidence": evidence,
        "recommended_fix_strategy": _first_text(code_analysis.get("recommended_fix_strategy"),
                                                 code_analysis.get("recommendedFixStrategy"),
                                                 recommended_action.get("primary_recommendation"),
                                                 single_problem.get("code_fix_suggestion")),
        "minimum_safe_change": _first_text(code_analysis.get("minimum_safe_change"),
                                           code_analysis.get("minimumSafeChange"),
                                           single_problem.get("minimum_safe_change")),
        "alternative_fix_strategies": _as_list(code_analysis.get("alternative_fix_strategies") or
                                                 code_analysis.get("alternativeFixStrategies") or
                                                 recommended_action.get("alternative_actions")),
        "potential_risks": _as_list(code_analysis.get("potential_risks") or
                                     code_analysis.get("potentialRisks") or
                                     recommended_action.get("risks")),
        "verification_plan": _as_dict(analysis.get("verification_plan") or code_analysis.get("verification_plan")),
        "impact_analysis": _as_dict(code_analysis.get("impact_analysis") or code_analysis.get("impactAnalysis")),
        "documentation_insights": {},
        "evidence_analysis": evidence_analysis,
        "remaining_fixes": remaining_fixes,
        "patch_applied": bool(code_patch.get("patch_applied") is True),
        "codingStandardsProfile": "classic-asp-team",
        "changedRegion": primary_region,
        "changedRegions": regions,
    }


def _resolve_repo_root(state: Dict[str, Any], code_analysis: Dict[str, Any], code_patch: Dict[str, Any]) -> Path:
    configured = _first_text(
        code_analysis.get("repo_root"),
        code_analysis.get("repository_root"),
        os.getenv("BASE_ROOT_DIRECTORY"),
        state.get("repo_root"),
        state.get("repository_root"),
        code_patch.get("repo_root"),
        code_patch.get("repository_root"),
    )
    if not configured:
        raise ValueError("Repository root is not configured for full-source code review.")
    try:
        repo_root = Path(configured).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Repository root for full-source code review is invalid: {configured}") from exc
    if not repo_root.is_dir():
        raise ValueError(f"Repository root for full-source code review is not a directory: {repo_root}")
    return repo_root


def _normalize_file_key(file_name: str) -> str:
    text = str(file_name or "").strip().replace("\\", "/")
    return text.lstrip("./").lower()


def _same_file(first: str, second: str) -> bool:
    a = _normalize_file_key(first)
    b = _normalize_file_key(second)
    if not a or not b:
        return False
    return a == b or a.endswith("/" + b) or b.endswith("/" + a)


def _resolve_target_path(file_name: str, repo_root: Path) -> tuple[Path | None, str]:
    raw = str(file_name or "").strip()
    if not raw:
        return None, ""

    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = repo_root / candidate

    try:
        resolved = candidate.resolve()
    except Exception:
        resolved = candidate

    if resolved.is_file():
        try:
            display_file = resolved.relative_to(repo_root.resolve()).as_posix()
        except (ValueError, OSError):
            display_file = resolved.name
        return resolved, display_file

    try:
        display_file = resolved.relative_to(repo_root.resolve()).as_posix()
    except (ValueError, OSError):
        display_file = raw.replace("\\", "/").lstrip("./")
    return None, display_file


def _read_applied_source(file_name: str, repo_root: Path) -> tuple[str, str]:
    target, display_file = _resolve_target_path(file_name, repo_root)
    if target is None:
        raise ValueError(f"Full patched source file was not found: {file_name} (repository root: {repo_root}).")

    try:
        target.relative_to(repo_root)
    except ValueError as exc:
        raise ValueError(f"Patched source file is outside the configured repository root: {file_name}") from exc

    for encoding in ("utf-8", "utf-8-sig"):
        try:
            source = target.read_text(encoding=encoding)
            if not source.strip():
                raise ValueError(f"Full patched source file is empty: {display_file}")
            return source, display_file
        except UnicodeDecodeError:
            continue
        except OSError as exc:
            raise ValueError(f"Unable to read full patched source file {display_file}: {exc}") from exc
    raise ValueError(f"Full patched source file is not valid UTF-8 text: {display_file}")


def _diff_for_file(diff_by_file: Dict[str, str], file_name: str) -> str:
    if file_name in diff_by_file:
        return diff_by_file[file_name]
    for candidate, diff in diff_by_file.items():
        if _same_file(candidate, file_name):
            return diff
    return ""


def _find_file_dict(entries: List[Any], file_name: str) -> Dict[str, Any]:
    for entry in entries:
        if isinstance(entry, dict) and _same_file(str(entry.get("file") or ""), file_name):
            return entry
    return {}
