"""Code development agent: turns approved analysis into a checked patch."""

from functools import partial
import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.runs.events import publish_progress
from app.agents.code_development.constants import CONTEXT_BUFFER
from app.agents.code_development.generation import PatchGenerationMixin
from app.agents.code_development.models import PatchChange, PatchProposal  # noqa: F401
from app.agents.code_development.patching import PatchApplyMixin
from app.agents.code_development.report_context import ReportContextMixin
from app.agents.code_development.source_files import SourceFileMixin
from app.agents.rerun_context import rerun_prompt_context
from app.llm.usage import normalize_llm_usage
from app.workflow.state import AgentState


class CodingAgent(ReportContextMixin, SourceFileMixin, PatchGenerationMixin, PatchApplyMixin):
    def __init__(self) -> None:
        self.logger_name = "Code Development Agent"
        self.last_llm_usage = normalize_llm_usage()

    def _patch_from_checked_fixes(self, lines: List[str], target_file: Path, file_fixes: List[Dict[str, Any]],
                                  report: Dict[str, Any], ticket_id: str) -> Tuple[Optional[Tuple[Path, PatchProposal, Any]], List[Dict[str, Any]]]:
        """The checked fixes of one file as one patch; fixes that cannot be patched are returned with the reason."""
        accepted: List[Dict[str, Any]] = []
        left_over: List[Dict[str, Any]] = []
        entry: Optional[Tuple[Path, PatchProposal, Any]] = None
        for fix in file_fixes:
            try:
                proposal = self.patch_from_fixes(lines, accepted + [fix], report,
                                                 ticket_id=ticket_id, target_file=target_file)
                validation = self.validate_patch(proposal, target_file)
                if not validation.valid:
                    raise ValueError("; ".join(validation.errors))
            except Exception as exc:
                left_over.append({**fix, "problem": f"{fix.get('file')}: {exc}"})
                continue
            accepted.append(fix)
            entry = (target_file, proposal, validation)
        return entry, left_over

    def _patch_file(self, ticket_id: str, report: Dict[str, Any], repo_root: str, target_file: Path,
                    locations: List[Dict[str, Any]], file_fixes: List[Dict[str, Any]],
                    usage_parts: List[Dict[str, Any]], usage_marker: Dict[str, Any],
                    unchecked: List[Dict[str, Any]], other_changes: str = ""):
        """Patch one file. Returns (entry or None, source, problems, fixes left unpatched)."""
        lines = self.load_file_lines(target_file)
        language = self.language_of(target_file)
        ranges = self.function_ranges(repo_root, target_file)
        spans = [(min(loc["start"], len(lines)), min(loc["end"], len(lines))) for loc in locations if lines]
        context_lines = self._windows(lines, spans)
        shown = "\n".join(context_lines)
        blocks: List[str] = []
        for start, end in spans:
            found = self.expand_to_function(lines, start, end, language=language, ranges=ranges)
            window = lines[max(0, start - 1 - CONTEXT_BUFFER):min(len(lines), end + CONTEXT_BUFFER)]
            if found == window:
                continue  # no enclosing function: this is only the fallback window, which repeats the context
            block = "\n".join(found)
            if block and block not in shown and block not in blocks and block.count("\n") < 400:
                blocks.append(block)
        function_block = "\n\n".join(blocks).split("\n") if blocks else []
        snippet = "\n\n".join(f"lines {s}-{e}:\n" + "\n".join(lines[s - 1:e]) for s, e in spans)
        likely_file = {"file": str(locations[0]["file"]), "line_range": ", ".join(f"{s}-{e}" for s, e in spans)}
        optional = all(loc.get("optional") for loc in locations)
        prompt = self.build_patch_prompt(
            ticket_id=ticket_id, file_path=str(target_file), analysis_report=report, likely_file=likely_file,
            snippet=snippet, code_fix_suggestion=self._recommendation(report, file_fixes, unchecked, str(locations[0]["file"])),
            context_lines=context_lines, function_block=function_block,
            other_changes=other_changes, optional=optional)

        errors: List[str] = []
        flagged: Optional[Tuple[Path, PatchProposal, Any]] = None  # applies cleanly but does not parse
        for _ in range(2):  # the second try gets the reasons the first was rejected
            request = prompt if not errors else (
                prompt + "\nYour previous patch was rejected:\n- " + "\n- ".join(errors)
                + "\nReturn a corrected PatchProposal.\n")
            try:
                proposal = self.generate_patch(
                    ticket_id=ticket_id, target_file=target_file, likely_file=likely_file, single_problem={},
                    context_lines=context_lines, function_block=function_block, patch_prompt=request)
            except Exception as exc:  # no model, no key, a provider error: retrying with the same input will not help
                errors = [str(exc)]
                break
            if self.last_llm_usage is not usage_marker:
                usage_parts.append(self.last_llm_usage)
                self.last_llm_usage = usage_marker
            if optional and not proposal.changes:
                return None, "", [], [{"file": str(locations[0]["file"]), "problem":
                                       f"{target_file.name}: cited as evidence; no change needed according to the model."}]
            proposal = self._annotate_ticket_marker(target_file, proposal, ticket_id)
            validation = self.validate_patch(proposal, target_file)
            if not validation.valid:
                errors = validation.errors
                continue
            broken = self._breakage(target_file, proposal)
            if broken:
                errors, flagged = broken, (target_file, proposal, validation)
                continue
            return (target_file, proposal, validation), "model", [], []

        name = target_file.name
        if file_fixes:
            entry, left_over = self._patch_from_checked_fixes(lines, target_file, file_fixes, report, ticket_id)
            if entry is not None:
                return entry, "analysis_fixes_fallback", [f"{name}: model patch not used: {e}" for e in errors], left_over
            reason = f" (the model also failed: {'; '.join(errors)})" if errors else ""
            return None, "", [], [{**fix, "problem": f"{fix['problem']}{reason}"} for fix in left_over]
        if flagged is not None:
            return flagged, "model", [], []  # the structure warnings on the approval screen say it may not parse
        return None, "", [f"{name}: model patch failed: {e}" for e in errors], []

    def execute(self, state: AgentState) -> Dict[str, Any]:
        note = partial(publish_progress, "Code Development Agent")
        logs: List[str] = []
        state_dict = dict(state or {})

        try:
            report = self._get_report(state_dict)
            ticket_id = self._extract_ticket_id(state_dict)
            repo_root = self._normalize_repo_root(state_dict)
            review_feedback = state_dict.get("review_feedback")
            is_rework = state_dict.get("human_decision") == "rework"
            previous_patch = state_dict.get("code_patch")
            logs.append(note(f"Reworking the patch for '{ticket_id}' after the failed review." if is_rework
                             else f"Preparing a patch for '{ticket_id}'."))
            if is_rework:
                if not isinstance(review_feedback, dict) or str(
                    review_feedback.get("overallResult") or review_feedback.get("overall_result") or ""
                ).strip().upper() != "FAIL":
                    raise ValueError("A failed code review report is required for rework.")
                report = {
                    **report,
                    "review_feedback_for_rework": review_feedback,
                    "previous_patch_for_rework": previous_patch if isinstance(previous_patch, dict) else {},
                }

            if report.get("code_change_required") is not True:
                needs_change = report.get("needs_code_change")
                if needs_change is not True:
                    raise ValueError("code_analysis_report.code_change_required must be true.")

            jira = state_dict.get("jira_raw_data")
            if isinstance(jira, dict):
                report = {**report, "ticket_summary": jira.get("Summary"), "ticket_description": jira.get("Description")}

            locations = self._locations(report)
            if is_rework:
                review_locations = self._review_locations(review_feedback)
                if review_locations:
                    locations = review_locations
            if not locations:
                raise ValueError("code_analysis_report names no file and line range to fix.")

            checked_fixes = [] if is_rework else [
                f for f in (report.get("fixes") or [])
                if isinstance(f, dict) and f.get("file") and f.get("old_code")
            ]
            remaining_fixes: List[Dict[str, Any]] = []
            entries: List[Tuple[Path, PatchProposal, Any]] = []
            sources: List[str] = []
            model_errors: List[str] = []

            def fail(errors: List[str]) -> Dict[str, Any]:
                return {
                    "code_patch": None,
                    "logs": [
                        *logs,
                        note(f"Patch validation failed for ticket '{ticket_id}'."),
                        *[note(str(error)) for error in errors],
                    ],
                    "current_step": "code_development",
                    "completed_steps": [],
                    "step_outputs": {"code_development": None},
                    # Nothing to approve: the graph ends the run on a missing patch (see workflow). The state
                    # keeps the last non-None value, so "" is what clears the finished approval.
                    "pending_approval": "",
                    "approval_next": "",
                    "llm_usage": self.last_llm_usage,
                    "error": "; ".join(errors),
                }

            # The model writes the fix. Code analysis located the problem and recommended a fix; the
            # recommendation is a hint, and its checked edits are only the fallback if the model fails.
            usage_marker = self._zero_usage()
            self.last_llm_usage = usage_marker
            usage_parts: List[Dict[str, Any]] = []
            by_file: Dict[str, List[Dict[str, Any]]] = {}
            for location in locations:
                by_file.setdefault(location["file"], []).append(location)
            made: Dict[str, PatchProposal] = {}
            for file_name, file_locations in by_file.items():
                file_fixes = [f for f in checked_fixes if str(f["file"]).strip() == file_name]
                unchecked = [] if is_rework else [
                    f for f in (report.get("rejected_fixes") or [])
                    if isinstance(f, dict) and str(f.get("file") or "").strip() == file_name
                ]
                try:
                    target_file = self.load_file(repo_root, {"file": file_name})
                except Exception as exc:  # listed for the reviewer, never silently dropped
                    remaining_fixes += [{**fix, "problem": f"{file_name}: {exc}"} for fix in file_fixes + unchecked] \
                        or [{"file": file_name, "problem": f"{file_name}: {exc}"}]
                    continue
                logs.append(note(f"Asking the model to patch {file_name}."))
                entry, source, problems, left_over = self._patch_file(
                    ticket_id, report, repo_root, target_file, file_locations, file_fixes, usage_parts, usage_marker,
                    unchecked, self._other_changes(file_name, report, by_file, made))
                remaining_fixes += left_over
                # Only the model can deal with a place that has no checked edit. When its patch is not
                # used, say so (with no checked fix at all, `problems` already names the file).
                if file_fixes and source != "model":
                    remaining_fixes += [
                        {**place, "problem": f"{file_name}:{place.get('start_line')}-{place.get('end_line')}: "
                                             f"not patched. {place.get('why')} ({place.get('problem')})"}
                        for place in unchecked]
                if entry is None:
                    remaining_fixes += [{"file": file_name, "problem": problem} for problem in problems]
                    logs.append(note(f"No usable patch for {file_name}."))
                    continue
                if source == "analysis_fixes_fallback":
                    model_errors += problems
                logs.append(note(f"Patch for {file_name} passed validation."))
                entries.append(entry)
                made[file_name] = entry[1]
                sources.append(source)
            self.last_llm_usage = self._sum_usage(usage_parts)
            if not entries:
                return fail([str(f.get("problem")) for f in remaining_fixes])
            patch_source = sources[0] if len(set(sources)) == 1 else "mixed"
            target_file, patch_proposal, validation = entries[0]
            patched_files: List[Dict[str, str]] = []
            patches: List[Dict[str, Any]] = []
            warnings: List[str] = []
            for entry_index, (entry_file, entry_proposal, _) in enumerate(entries):
                # Each language is checked the way it is written: block keywords, brackets, or a real parser.
                checked = self.validate_structure(
                    entry_file,
                    self._read_text_with_encoding(entry_file)[0],
                    self.apply_changes_for_preview(entry_file, entry_proposal),
                )
                warnings += [f"{entry_file.name}: {w}" if len(entries) > 1 else w for w in checked["warnings"]]
                # Show repo-relative paths: the absolute path would expose the server's folder layout.
                display_path = self._display_path(entry_file, repo_root)
                patched_files.append({"file_path": display_path,
                                      "diff": self.generate_diff(entry_file, entry_proposal, display_path)})
                patches.append({"file_path": str(entry_file), "patch": entry_proposal.model_dump(),
                                "source": sources[entry_index]})
            logs.append(note(f"Structure checked in {len(entries)} file(s): {len(warnings)} warning(s)."))
            structural_validation = {"warnings": warnings}
            diff_text = "\n".join(item["diff"] for item in patched_files)
            approval_payload = self.request_approval(patch_proposal, diff_text, structural_validation)
            code_patch = {
                "ticket_id": ticket_id,
                "patched_files": patched_files,
                "summary": "; ".join(dict.fromkeys(p.summary for _, p, _ in entries if p.summary)) or patch_proposal.summary,
                "risk": patch_proposal.risk,
                "status": "WAITING_APPROVAL",
                "patch": patch_proposal.model_dump(),  # the first patch, for older readers
                "patches": patches,                   # every patch, applied together on approval
                "patch_applied": False,
                "validation": {
                    "match_count": validation.match_count,
                    "structural_warnings": warnings,
                    # "model", "analysis_fixes_fallback" (the model failed, the checked fix from code
                    # analysis was used instead) or "mixed" when files differ.
                    "source": patch_source,
                    "model_errors": model_errors,
                },
                # Checked edits that could not be turned into a valid patch, with the reason.
                "remaining_fixes": remaining_fixes,
                "llm_usage": self.last_llm_usage,
                "error": None,
            }

            response = {
                "code_patch": self._with_earlier_patches(code_patch, state_dict.get("code_patch")),
                "logs": [*logs, note("Patch validated and awaits approval.")],
                "current_step": "code_development",
                "completed_steps": ["code_development"],
                "step_outputs": {"code_development": code_patch},
                "pending_approval": "code_development",
                "approval_next": "code_review",
                "error": None,
            }

            # Keep the approval payload available to API and workflow clients.
            response.update(approval_payload)
            return response
        except Exception as exc:
            error_message = f"Code development failed: {exc}"
            return {
                "code_patch": None,
                "logs": [*logs, note(f"Error: {error_message}")],
                "current_step": "code_development",
                "completed_steps": [],
                "step_outputs": {"code_development": None},
                "pending_approval": "",
                "approval_next": "",
                "error": error_message,
            }

    def generate_report(
        self,
        ticket_id: str,
        file_path: Path,
        backup_file: Optional[Path],
        patch_applied: bool,
        patch: PatchProposal,
        validation: Dict[str, Any],
        risk: str,
        summary: str,
    ) -> Dict[str, Any]:
        return {
            "ticket_id": ticket_id,
            "file_modified": str(file_path),
            "backup_file": str(backup_file) if backup_file is not None else None,
            "patch_applied": patch_applied,
            "changes_count": len(patch.changes),
            "risk": risk,
            "summary": summary,
            "validation": validation,
        }


def run_code_development(state: AgentState) -> Dict[str, Any]:
    agent = CodingAgent()
    rerun_context = rerun_prompt_context(state, "code_development")
    if not rerun_context:
        return agent.execute(state)

    rerun_state = dict(state)
    report = dict(rerun_state.get("code_analysis_report") or {})
    report["user_guidance"] = "\n\n".join(
        part for part in (str(report.get("user_guidance") or "").strip(), rerun_context) if part
    )
    rerun_state["code_analysis_report"] = report
    return agent.execute(rerun_state)
