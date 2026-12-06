import datetime
import difflib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from app.graph.state import AgentState
from app.utils import normalize_llm_usage

load_dotenv()
CONTEXT_BUFFER = 200
VBSCRIPT_SUFFIXES = {".asp", ".inc", ".asa", ".vbs", ".bas", ".cls", ".vb"}


class PatchChange(BaseModel):
    operation: str
    old_code: str
    new_code: str


class PatchProposal(BaseModel):
    summary: str
    risk: str
    changes: List[PatchChange] = Field(min_length=1)


class CodePatchOutput(BaseModel):
    ticket_id: str
    patched_files: List[Dict[str, str]]
    summary: str


class PatchValidationResult(BaseModel):
    valid: bool = False
    errors: List[str] = Field(default_factory=list)
    match_count: int = 0
    replacement_applied: bool = False


class CodingAgent:
    def __init__(self) -> None:
        self.logger_name = "Code Development Agent"
        self.last_llm_usage = normalize_llm_usage()

    def _get_report(self, state: Dict[str, Any]) -> Dict[str, Any]:
        report = state.get("code_analysis_report")
        if not isinstance(report, dict):
            raise ValueError("Code analysis report is missing.")
        return report

    def _normalize_repo_root(self, state: Dict[str, Any]) -> str:
        report = self._get_report(state)
        report_root = report.get("repo_root") or report.get("repository_root")
        if isinstance(report_root, str) and report_root.strip():
            return str(Path(report_root).expanduser().resolve())

        repo_root = os.getenv("BASE_ROOT_DIRECTORY")
        if not isinstance(repo_root, str) or not repo_root.strip():
            raise ValueError("code_analysis_report.repo_root is required.")
        return str(Path(repo_root).expanduser().resolve())

    def _extract_ticket_id(self, state: Dict[str, Any]) -> str:
        report = self._get_report(state)
        ticket_id = report.get("ticket_id")
        if not isinstance(ticket_id, str) or not ticket_id.strip():
            raise ValueError("code_analysis_report.ticket_id is required.")
        return ticket_id.strip()

    def _extract_likely_files(self, state: Dict[str, Any]) -> List[Dict[str, Any]]:
        report = self._get_report(state)
        candidates = report.get("likely_files")

        if not isinstance(candidates, list) or not candidates:
            fallback: List[Dict[str, Any]] = []

            target_files = report.get("target_files")
            if isinstance(target_files, list):
                fallback.extend(
                    {"file": str(file_name).strip(), "line_range": ""}
                    for file_name in target_files
                    if isinstance(file_name, str) and file_name.strip()
                )

            evidence = report.get("evidence")
            if isinstance(evidence, list):
                for item in evidence:
                    if not isinstance(item, dict):
                        continue
                    file_name = str(item.get("file") or "").strip()
                    line_range = str(item.get("line_range") or "").strip()
                    if file_name:
                        fallback.append({"file": file_name, "line_range": line_range})

            root_cause = report.get("root_cause")
            if isinstance(root_cause, dict):
                file_name = str(root_cause.get("file") or "").strip()
                line_range = str(root_cause.get("line_range") or "").strip()
                if file_name:
                    fallback.append({"file": file_name, "line_range": line_range})

            candidates = fallback

        if not isinstance(candidates, list) or not candidates:
            raise ValueError("code_analysis_report.likely_files is required and must contain at least one file.")
        if not all(isinstance(candidate, dict) for candidate in candidates):
            raise ValueError("Every item in code_analysis_report.likely_files must be an object.")

        normalized: List[Dict[str, Any]] = []
        seen = set()
        for candidate in candidates:
            file_name = str(candidate.get("file") or "").strip()
            line_range = str(candidate.get("line_range") or "").strip()
            key = (file_name, line_range)
            if file_name and key not in seen:
                normalized.append({**candidate, "file": file_name, "line_range": line_range})
                seen.add(key)
        if not normalized:
            raise ValueError("code_analysis_report.likely_files is required and must contain at least one file.")
        return normalized

    def _extract_single_problem(self, state: Dict[str, Any]) -> Dict[str, Any]:
        report = self._get_report(state)
        single_problem = report.get("single_problem_file")
        if isinstance(single_problem, dict):
            return single_problem

        root_cause = report.get("root_cause")
        if isinstance(root_cause, dict):
            fallback = {
                "file": str(root_cause.get("file") or "").strip(),
                "line_range": str(root_cause.get("line_range") or "").strip(),
                "function": str(root_cause.get("function") or "").strip(),
                "snippet": "",
                "code_fix_suggestion": str(report.get("recommended_fix_strategy") or "").strip(),
            }
            evidence = report.get("evidence")
            if isinstance(evidence, list):
                for item in evidence:
                    if isinstance(item, dict) and str(item.get("snippet") or "").strip():
                        fallback["snippet"] = str(item.get("snippet") or "").strip()
                        break
            if fallback["file"] or fallback["snippet"]:
                return fallback

        raise ValueError("code_analysis_report.single_problem_file is required.")

    def execute(self, state: AgentState) -> Dict[str, Any]:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        state_dict = dict(state or {})

        try:
            report = self._get_report(state_dict)
            ticket_id = self._extract_ticket_id(state_dict)
            repo_root = self._normalize_repo_root(state_dict)
            likely_files = self._extract_likely_files(state_dict)
            single_problem = self._extract_single_problem(state_dict)

            if report.get("code_change_required") is not True:
                needs_change = report.get("needs_code_change")
                if needs_change is not True:
                    raise ValueError("code_analysis_report.code_change_required must be true.")

            first_candidate = likely_files[0]
            if not isinstance(first_candidate.get("file"), str) or not first_candidate["file"].strip():
                raise ValueError("The first likely_files item requires a non-empty file value.")
            if not isinstance(first_candidate.get("line_range"), str) or not first_candidate["line_range"].strip():
                raise ValueError("The first likely_files item requires a line_range value.")

            checked_fixes = [f for f in (report.get("fixes") or [])
                             if isinstance(f, dict) and f.get("file") and f.get("old_code")]
            remaining_fixes: List[Dict[str, Any]] = []
            entries: List[Tuple[Path, PatchProposal, Any]] = []

            def fail(errors: List[str]) -> Dict[str, Any]:
                return {
                    "code_patch": None,
                    "logs": [
                        f"[{timestamp}] [Code Development Agent] Patch validation failed for ticket '{ticket_id}'.",
                        *[f"[{timestamp}] [Code Development Agent] {error}" for error in errors],
                    ],
                    "current_step": "code_development",
                    "completed_steps": [],
                    "step_outputs": {"code_development": None},
                    "pending_approval": "code_development",
                    "approval_next": "code_review",
                    "llm_usage": self.last_llm_usage,
                    "error": "; ".join(errors),
                }

            if checked_fixes:
                # Code Analysis already located and checked the edits: one patch per edit, no model call.
                patch_source = "analysis_fixes"
                # Usage is known, and it is zero: not "unavailable", and not left over from an earlier run.
                self.last_llm_usage = normalize_llm_usage(
                    {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "call_count": 0,
                     "usage_available": True, "source": "provider"},
                    provider=(os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "unknown"),
                    model=os.getenv("LLM_MODEL", ""))
                for fix in checked_fixes:
                    try:
                        fix_file = self.load_file(repo_root, {"file": fix["file"]})
                        fix_proposal = self.patch_from_fix(self.load_file_lines(fix_file), fix, report)
                        fix_validation = self.validate_patch(fix_proposal, fix_file)
                        if not fix_validation.valid:
                            raise ValueError("; ".join(fix_validation.errors))
                    except Exception as exc:  # listed for the reviewer, never silently dropped
                        remaining_fixes.append({**fix, "problem": f"{fix['file']}: {exc}"})
                        continue
                    entries.append((fix_file, fix_proposal, fix_validation))
                if not entries:
                    return fail([f["problem"] for f in remaining_fixes])
            else:
                patch_source = "model"
                snippet = single_problem.get("snippet")
                fix_suggestion = single_problem.get("code_fix_suggestion")
                if not isinstance(snippet, str) or not snippet.strip():
                    raise ValueError("code_analysis_report.single_problem_file.snippet is required.")
                if not isinstance(fix_suggestion, str) or not fix_suggestion.strip():
                    raise ValueError("code_analysis_report.single_problem_file.code_fix_suggestion is required.")

                target_file = self.load_file(repo_root, first_candidate)
                target_lines = self.load_file_lines(target_file)
                parsed_range = self.parse_line_range(first_candidate["line_range"])
                context_lines = self.extract_context(target_lines, parsed_range[0], parsed_range[1], CONTEXT_BUFFER)
                function_block = self.expand_to_function(target_lines, parsed_range[0], parsed_range[1])
                patch_prompt = self.build_patch_prompt(
                    ticket_id=ticket_id,
                    file_path=str(target_file),
                    analysis_report=report,
                    likely_file=first_candidate,
                    snippet=snippet,
                    code_fix_suggestion=fix_suggestion,
                    context_lines=context_lines,
                    function_block=function_block,
                )

                patch_proposal = self.generate_patch(
                    ticket_id=ticket_id,
                    target_file=target_file,
                    likely_file=first_candidate,
                    single_problem=single_problem,
                    context_lines=context_lines,
                    function_block=function_block,
                    patch_prompt=patch_prompt,
                )

                validation = self.validate_patch(patch_proposal, target_file)
                if not validation.valid:
                    return fail(validation.errors)
                entries.append((target_file, patch_proposal, validation))

            target_file, patch_proposal, validation = entries[0]
            patched_files: List[Dict[str, str]] = []
            patches: List[Dict[str, Any]] = []
            warnings: List[str] = []
            for entry_file, entry_proposal, _ in entries:
                # Function/End Function counting only means something in VBScript files.
                is_vbscript = entry_file.suffix.lower() in VBSCRIPT_SUFFIXES
                checked = (self.validate_vbscript_structure_text(self.apply_changes_for_preview(entry_file, entry_proposal))
                           if is_vbscript else {"warnings": []})
                warnings += [f"{entry_file.name}: {w}" if len(entries) > 1 else w for w in checked["warnings"]]
                patched_files.append({"file_path": str(entry_file),
                                      "diff": self.generate_diff(entry_file, entry_proposal)})
                patches.append({"file_path": str(entry_file), "patch": entry_proposal.model_dump()})
            structural_validation = {"warnings": warnings}
            diff_text = "\n".join(item["diff"] for item in patched_files)
            approval_payload = self.request_approval(patch_proposal, diff_text, structural_validation)
            code_patch = {
                "ticket_id": ticket_id,
                "patched_files": patched_files,
                "summary": patch_proposal.summary,
                "risk": patch_proposal.risk,
                "status": "WAITING_APPROVAL",
                "patch": patch_proposal.model_dump(),  # the first patch, for older readers
                "patches": patches,                   # every patch, applied together on approval
                "patch_applied": False,
                "validation": {
                    "match_count": validation.match_count,
                    "structural_warnings": warnings,
                    "source": patch_source,
                },
                # Checked edits that could not be turned into a valid patch, with the reason.
                "remaining_fixes": remaining_fixes,
                "llm_usage": self.last_llm_usage,
                "error": None,
            }

            response = {
                "code_patch": code_patch,
                "logs": [
                    f"[{timestamp}] [Code Development Agent] Preparing surgical patch for ticket '{ticket_id}'.",
                    f"[{timestamp}] [Code Development Agent] Patch validated and awaits approval.",
                ],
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
                "logs": [f"[{timestamp}] [Code Development Agent] Error: {error_message}"],
                "current_step": "code_development",
                "completed_steps": [],
                "step_outputs": {"code_development": None},
                "pending_approval": "code_development",
                "approval_next": "code_review",
                "error": error_message,
            }

    def load_file(self, repo_root: str, likely_file: Dict[str, Any]) -> Path:
        if not isinstance(likely_file, dict):
            raise ValueError("Likely file entry must be an object.")

        file_name = likely_file.get("file")
        if not isinstance(file_name, str) or not file_name.strip():
            raise ValueError("Likely file entry requires a non-empty file path.")

        if not isinstance(repo_root, str) or not repo_root.strip():
            raise ValueError("Repository root is required.")

        repo_path = Path(repo_root).expanduser().resolve()
        if not repo_path.exists() or not repo_path.is_dir():
            raise ValueError(f"Repository root not found or not a directory: {repo_path}")

        candidate = Path(file_name.strip())
        target_path = candidate.resolve() if candidate.is_absolute() else (repo_path / candidate).resolve()

        if not target_path.is_relative_to(repo_path):
            raise ValueError(f"Target file is outside the repository: {target_path}")
        if not target_path.exists() or not target_path.is_file():
            raise FileNotFoundError(f"Target file not found: {target_path}")
        return target_path

    def _read_text_with_encoding(self, path: Path) -> Tuple[str, str]:
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            return raw.decode("utf-8-sig", errors="strict"), "utf-8-sig"

        encodings = ["utf-8", "cp1252", "latin-1"]
        for encoding in encodings:
            try:
                return raw.decode(encoding, errors="strict"), encoding
            except UnicodeDecodeError:
                continue
        raise UnicodeDecodeError("utf-8", b"", 0, 1, f"Unable to decode file: {path}")

    def load_file_lines(self, path: Path) -> List[str]:
        text, _ = self._read_text_with_encoding(path)
        return text.splitlines()

    def parse_line_range(self, line_range: str) -> Tuple[int, int]:
        cleaned = line_range.strip()
        if not cleaned:
            raise ValueError("line_range is empty.")

        match = re.search(r"(\d+)\s*[-–]\s*(\d+)", cleaned)
        if match:
            start, end = int(match.group(1)), int(match.group(2))
            if start < 1 or end < start:
                raise ValueError(f"Invalid line_range: {line_range}")
            return start, end

        single_match = re.fullmatch(r"\s*(\d+)\s*", cleaned)
        if single_match:
            value = int(single_match.group(1))
            if value < 1:
                raise ValueError(f"Invalid line_range: {line_range}")
            return value, value

        raise ValueError(f"Invalid line_range format: {line_range}")

    def extract_context(self, lines: List[str], start_line: int, end_line: int, buffer: int = CONTEXT_BUFFER) -> List[str]:
        start_idx = max(0, start_line - 1 - buffer)
        end_idx = min(len(lines), end_line + buffer)
        return lines[start_idx:end_idx]

    def expand_to_function(self, lines: List[str], start_line: int, end_line: int) -> List[str]:
        start_idx = max(0, start_line - 1 - CONTEXT_BUFFER)
        end_idx = min(len(lines), end_line + CONTEXT_BUFFER)

        block_start = None
        block_end = None
        for idx in range(start_idx, min(len(lines), start_idx + 2000)):
            line = lines[idx]
            if re.search(r"^\s*(?:Public\s+|Private\s+)?(?:Function|Sub)\s+\w+\s*\(", line, flags=re.IGNORECASE):
                block_start = idx
                break

        if block_start is not None:
            for idx in range(block_start + 1, len(lines)):
                line = lines[idx]
                if re.search(r"^\s*End\s+(?:Function|Sub)\s*", line, flags=re.IGNORECASE):
                    block_end = idx
                    break

            if block_start is not None and block_end is not None:
                return lines[block_start:block_end + 1]

        return lines[start_idx:end_idx]

    def patch_from_fix(self, lines: List[str], fix: Dict[str, Any], report: Dict[str, Any]) -> PatchProposal:
        """One replace change from a checked fix, widened with neighbouring lines until it is unique in the file."""
        start, end = int(fix["start_line"]), int(fix["end_line"])
        new_lines = str(fix.get("new_code") or "").splitlines()
        expected = [line.rstrip() for line in str(fix.get("old_code") or "").splitlines()]
        if [line.rstrip() for line in lines[start - 1:end]] != expected:
            raise ValueError(f"The file no longer matches what code analysis saw at {fix.get('file')}:{start}-{end}.")
        whole = "\n".join(lines)
        for pad in range(0, 6):
            first, last = max(0, start - 1 - pad), min(len(lines), end + pad)
            old = "\n".join(lines[first:last])
            if old.strip() and whole.count(old) == 1:
                new = "\n".join(lines[first:start - 1] + new_lines + lines[end:last])
                root_cause = report.get("root_cause")
                reason = (root_cause.get("reason") if isinstance(root_cause, dict) else "") or ""
                return PatchProposal(
                    summary=str(fix.get("why") or reason or "Apply the checked fix from code analysis."),
                    risk=f"Checked against the file: old_code matched once, syntax {fix.get('syntax', 'not checked')}.",
                    changes=[PatchChange(operation="replace", old_code=old, new_code=new)],
                )
        raise ValueError(f"The fix at {fix.get('file')}:{start}-{end} cannot be made into a unique patch.")

    def build_patch_prompt(
        self,
        ticket_id: str,
        file_path: str,
        analysis_report: Dict[str, Any],
        likely_file: Dict[str, Any],
        snippet: str,
        code_fix_suggestion: str,
        context_lines: List[str],
        function_block: List[str],
    ) -> str:
        return (
            "You are editing a legacy Classic ASP VBScript file.\n"
            "Generate the smallest safe replacement patch. Do not rewrite the full file.\n"
            f"Ticket ID: {ticket_id}\n"
            f"Target File: {file_path}\n"
            f"Likely file data: {json.dumps(likely_file, ensure_ascii=False)}\n"
            f"Summary: {json.dumps(analysis_report.get('summary'), ensure_ascii=False)}\n"
            f"Description: {json.dumps(analysis_report.get('description'), ensure_ascii=False)}\n"
            f"Affected area: {json.dumps(analysis_report.get('affected_area'), ensure_ascii=False)}\n"
            f"Expected behavior: {json.dumps(analysis_report.get('expected_behavior'), ensure_ascii=False)}\n"
            f"Actual behavior: {json.dumps(analysis_report.get('actual_behavior'), ensure_ascii=False)}\n"
            f"Symptoms: {json.dumps(analysis_report.get('symptoms'), ensure_ascii=False)}\n"
            f"Observations: {json.dumps(analysis_report.get('Observations'), ensure_ascii=False)}\n"
            f"Root cause analysis: {json.dumps(analysis_report.get('root_cause_analysis'), ensure_ascii=False)}\n"
            f"Key findings: {json.dumps(analysis_report.get('key_findings'), ensure_ascii=False)}\n"
            f"Recommended action: {json.dumps(analysis_report.get('recommended_action'), ensure_ascii=False)}\n"
            f"Relevant pages: {json.dumps(analysis_report.get('relevant_pages'), ensure_ascii=False)}\n"
            f"Screen context: {json.dumps(analysis_report.get('screen_context'), ensure_ascii=False)}\n"
            f"Decision: {json.dumps(analysis_report.get('decision'), ensure_ascii=False)}\n"
            f"Code fix suggestion: {code_fix_suggestion}\n"
            f"Required original snippet: {snippet}\n"
            "Current Code Context:\n" + "\n".join(context_lines) + "\n"
            "Nearest Function/Sub Block:\n" + "\n".join(function_block) + "\n"
            "Required output: exactly one JSON object matching PatchProposal with summary, risk, and changes[].\n"
            "The changes array must contain exactly one replace change.\n"
            "Each change must use operation=replace and contain exact source text in old_code.\n"
            "Preserve the original indentation and newline style; do not reformat surrounding code.\n"
            "If old_code is indented, new_code must use the same indentation level and structure.\n"
        )

    def _align_replacement_indentation(self, original_block: str, new_code: str) -> str:
        """Align a replacement with the source block while preserving relative indentation."""
        old_lines = self._normalize_newlines(original_block).splitlines()
        new_lines = self._normalize_newlines(new_code).splitlines()
        if not old_lines or not new_lines:
            return new_code

        def leading(line: str) -> str:
            return line[: len(line) - len(line.lstrip())]

        old_indent = leading(next((line for line in old_lines if line.strip()), ""))
        new_base_indent = leading(next((line for line in new_lines if line.strip()), ""))
        old_indents = [leading(line) for line in old_lines]

        aligned: List[str] = []
        for index, line in enumerate(new_lines):
            if not line.strip():
                aligned.append("")
                continue

            line_indent = leading(line)
            if line_indent:
                remainder = line_indent[len(new_base_indent):] if line_indent.startswith(new_base_indent) else line_indent
                aligned.append(old_indent + remainder + line[len(line_indent):])
            elif index < len(old_indents):
                corresponding_indent = old_indents[index]
                aligned.append(corresponding_indent + line[len(line_indent):])
            else:
                aligned.append(old_indent + line[len(line_indent):])
        return "\n".join(aligned)

    def _get_api_key(self, provider: str) -> Optional[str]:
        aliases = {
            "openai": ["OPENAI_API_KEY", "API_KEY"],
            "azure": ["AZURE_OPENAI_API_KEY", "API_KEY"],
            "google": ["GOOGLE_API_KEY", "API_KEY"],
            "anthropic": ["ANTHROPIC_API_KEY", "API_KEY"],
            "groq": ["GROQ_API_KEY", "API_KEY"],
        }
        for name in aliases.get(provider, ["API_KEY"]):
            value = os.getenv(name)
            if value and value.strip():
                return value.strip()
        return None

    def _build_langchain_model(self) -> Any:
        provider = (os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "").strip().lower()
        if not provider:
            raise ValueError("LLM_PROVIDER or API_PROVIDER is required for code patch generation.")

        api_key = self._get_api_key(provider)
        if not api_key:
            raise ValueError(f"Missing API key for code patch provider '{provider}'.")

        if provider == "openai":
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.1")),
                api_key=api_key,
            )
        if provider == "azure":
            from langchain_openai import AzureChatOpenAI
            endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
            deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
            if not endpoint or not deployment:
                raise ValueError("Azure code patch generation requires AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT.")
            return AzureChatOpenAI(
                azure_deployment=deployment,
                azure_endpoint=endpoint,
                api_key=api_key,
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.1")),
            )
        if provider in {"google", "gemini"}:
            from langchain_google_genai import ChatGoogleGenerativeAI
            return ChatGoogleGenerativeAI(
                model=os.getenv("GOOGLE_MODEL", "gemini-1.5-flash"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.1")),
                google_api_key=api_key,
            )
        if provider == "anthropic":
            from langchain_anthropic import ChatAnthropic
            return ChatAnthropic(
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.1")),
                api_key=api_key,
            )
        if provider == "groq":
            from langchain_groq import ChatGroq
            return ChatGroq(
                model=os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.1")),
                api_key=api_key,
            )
        raise ValueError(f"Unsupported code patch provider: {provider}")

    def generate_patch(
        self,
        ticket_id: str,
        target_file: Path,
        likely_file: Dict[str, Any],
        single_problem: Dict[str, Any],
        context_lines: List[str],
        function_block: List[str],
        patch_prompt: str,
    ) -> PatchProposal:
        del ticket_id, target_file, likely_file, single_problem, context_lines, function_block
        llm = self._build_langchain_model()

        try:
            from langchain_core.prompts import ChatPromptTemplate

            prompt = ChatPromptTemplate.from_messages([
                ("system", "You produce only valid structured patch proposals for legacy source files."),
                ("human", "{patch_request}"),
            ])

            structured_llm = getattr(llm, "with_structured_output", None)
            if structured_llm is not None:
                try:
                    structured_model = structured_llm(PatchProposal, include_raw=True)
                except TypeError:
                    structured_model = structured_llm(PatchProposal)
                result = (prompt | structured_model).invoke({"patch_request": patch_prompt})
                raw_response = result.get("raw") if isinstance(result, dict) else None
                if raw_response is not None:
                    self.last_llm_usage = normalize_llm_usage(raw_response, provider=(os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "unknown"), model=os.getenv("LLM_MODEL", ""))
                if isinstance(result, dict) and "parsed" in result:
                    parsed = result["parsed"]
                    if isinstance(parsed, PatchProposal):
                        return parsed
                    if isinstance(parsed, dict):
                        return PatchProposal.model_validate(parsed)
                if isinstance(result, PatchProposal):
                    return result
                if isinstance(result, dict):
                    return PatchProposal.model_validate(result)

            response = llm.invoke(prompt.format_messages(patch_request=patch_prompt))
            self.last_llm_usage = normalize_llm_usage(response, provider=(os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "unknown"), model=os.getenv("LLM_MODEL", ""))
            content = getattr(response, "content", str(response))
            if not isinstance(content, str):
                raise ValueError("The code patch model returned non-text content.")
            cleaned = content.strip()
            if cleaned.startswith("```"):
                cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
                cleaned = re.sub(r"\s*```$", "", cleaned)
            return PatchProposal.model_validate(json.loads(cleaned))
        except Exception as exc:
            raise ValueError(f"Code patch generation failed: {exc}")

    def validate_patch(self, patch: PatchProposal, file_path: Path) -> PatchValidationResult:
        errors: List[str] = []
        if patch is None:
            return PatchValidationResult(valid=False, errors=["Patch proposal is missing."])
        if not patch.changes:
            return PatchValidationResult(valid=False, errors=["Patch proposal contains no changes."])
        if len(patch.changes) != 1:
            return PatchValidationResult(valid=False, errors=["Patch proposal must contain exactly one replace change."])

        file_text, _ = self._read_text_with_encoding(file_path)
        normalized_file_text = self._normalize_newlines(file_text)
        total_matches = 0

        for index, change in enumerate(patch.changes, start=1):
            if change.operation != "replace":
                errors.append(f"Change {index} has unsupported operation '{change.operation}'.")
            if not change.old_code or not change.old_code.strip():
                errors.append(f"Change {index} has empty old_code.")
                continue
            if not change.new_code or not change.new_code.strip():
                errors.append(f"Change {index} has empty new_code.")
                continue
            if change.old_code == change.new_code:
                errors.append(f"Change {index} is a no-op.")

            normalized_old_code = self._normalize_newlines(change.old_code)
            exact_match_count = normalized_file_text.count(normalized_old_code)

            if exact_match_count == 1:
                match_count = 1
            else:
                _, _, flexible_match_count = self._find_flexible_match(normalized_file_text, normalized_old_code)
                match_count = flexible_match_count

            total_matches += match_count
            if match_count == 0:
                errors.append(f"Change {index} old_code was not found in the target file: {change.old_code[:80]}")
            elif match_count != 1:
                errors.append(f"Change {index} old_code is ambiguous: found {match_count} matches.")

        if errors:
            return PatchValidationResult(valid=False, errors=errors, match_count=total_matches)
        return PatchValidationResult(valid=True, errors=[], match_count=total_matches)

    def apply_changes_for_preview(self, file_path: Path, patch: PatchProposal) -> str:
        file_text, _ = self._read_text_with_encoding(file_path)
        normalized_file_text = self._normalize_newlines(file_text)
        updated_text = normalized_file_text
        newline = self._get_newline_style(file_text)

        for change in patch.changes:
            old_code = self._normalize_newlines(change.old_code)
            new_code = self._normalize_newlines(change.new_code)

            exact_match_count = updated_text.count(old_code)
            if exact_match_count == 1:
                updated_text = updated_text.replace(old_code, new_code, 1)
                continue

            start, end, flexible_match_count = self._find_flexible_match(updated_text, old_code)
            if flexible_match_count != 1:
                raise ValueError("Patch old_code is missing or ambiguous after flexible matching.")

            original_block = updated_text[start:end]
            indented_new_code = self._align_replacement_indentation(original_block, new_code)
            updated_text = updated_text[:start] + indented_new_code + updated_text[end:]

        return self._restore_newlines(updated_text, newline)

    def generate_diff(self, file_path: Path, patch: PatchProposal) -> str:
        original_text, _ = self._read_text_with_encoding(file_path)
        updated_text = self.apply_changes_for_preview(file_path, patch)
        original_lines = original_text.splitlines(keepends=True)
        updated_lines = updated_text.splitlines(keepends=True)
        return "".join(difflib.unified_diff(
            original_lines,
            updated_lines,
            fromfile=str(file_path),
            tofile=str(file_path),
            lineterm="",
        ))

    def request_approval(
        self,
        patch: PatchProposal,
        diff_text: str,
        structural_validation: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "status": "WAITING_APPROVAL",
            "patch": patch.model_dump(),
            "diff": diff_text,
            "structural_validation": structural_validation,
        }

    def create_backup(
        self,
        file_path: Path,
        backup_root: Optional[Path] = None,
        ticket_id: Optional[str] = None,
        repo_root: Optional[Path] = None,
    ) -> Path:
        timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")

        if backup_root is not None:
            backup_root = backup_root.resolve()
            backup_root.mkdir(parents=True, exist_ok=True)

            safe_ticket = re.sub(r"[^A-Za-z0-9_.-]+", "_", (ticket_id or "ticket").strip())
            ticket_dir = backup_root / safe_ticket

            if repo_root is not None:
                resolved_repo = repo_root.resolve()
                resolved_file = file_path.resolve()
                try:
                    relative_file = resolved_file.relative_to(resolved_repo)
                except ValueError as exc:
                    raise ValueError("Target file is outside the repository root.") from exc
                backup_path = ticket_dir / relative_file.parent / f"{file_path.name}.{timestamp}.bak"
            else:
                backup_path = ticket_dir / f"{file_path.name}.{timestamp}.bak"

            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_bytes(file_path.read_bytes())
            return backup_path

        backup_path = file_path.with_name(f"{file_path.name}.{timestamp}.bak")
        backup_path.write_bytes(file_path.read_bytes())
        return backup_path

    def apply_patch(
        self,
        file_path: Path,
        patch: PatchProposal,
        backup_root: Optional[Path] = None,
        ticket_id: Optional[str] = None,
        repo_root: Optional[Path] = None,
    ) -> Dict[str, Any]:
        validation = self.validate_patch(patch, file_path)
        if not validation.valid:
            raise ValueError("; ".join(validation.errors))

        backup_path = self.create_backup(
            file_path,
            backup_root=backup_root,
            ticket_id=ticket_id,
            repo_root=repo_root,
        )
        original_text, encoding = self._read_text_with_encoding(file_path)
        newline = self._get_newline_style(original_text)
        normalized_original = self._normalize_newlines(original_text)
        updated_text = normalized_original

        try:
            for change in patch.changes:
                old_code = self._normalize_newlines(change.old_code)
                new_code = self._normalize_newlines(change.new_code)

                if updated_text.count(old_code) == 1:
                    updated_text = updated_text.replace(old_code, new_code, 1)
                    continue

                start, end, flexible_match_count = self._find_flexible_match(updated_text, old_code)
                if flexible_match_count != 1:
                    raise ValueError("Patch old_code is missing or ambiguous after flexible matching.")

                original_block = updated_text[start:end]
                indented_new_code = self._align_replacement_indentation(original_block, new_code)
                updated_text = updated_text[:start] + indented_new_code + updated_text[end:]

            updated_text = self._restore_newlines(updated_text, newline)
            temporary_path = file_path.with_name(f".{file_path.name}.tmp")
            with temporary_path.open("w", encoding=encoding, newline="") as output:
                output.write(updated_text)
            temporary_path.replace(file_path)
        except Exception:
            with file_path.open("w", encoding=encoding, newline="") as output:
                output.write(original_text)
            raise

        return {
            "backup_file": str(backup_path),
            "patch_applied": True,
            "changes_count": len(patch.changes),
        }

    def apply_patch_set(
        self,
        targets: List[Tuple[Path, PatchProposal]],
        backup_root: Optional[Path] = None,
        ticket_id: Optional[str] = None,
        repo_root: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Apply patches to several files as one unit: all of them, or none.

        Every patch is checked against its file first. If a write fails part way, the
        files already written are put back from their backups.
        """
        if not targets:
            raise ValueError("No patches to apply.")
        for path, proposal in targets:
            result = self.validate_patch(proposal, path)
            if not result.valid:
                raise ValueError(f"{path.name}: " + "; ".join(result.errors))
            self.apply_changes_for_preview(path, proposal)

        done: List[Tuple[Path, str]] = []
        changes = 0
        try:
            for path, proposal in targets:
                applied = self.apply_patch(path, proposal, backup_root=backup_root,
                                           ticket_id=ticket_id, repo_root=repo_root)
                done.append((path, applied["backup_file"]))
                changes += applied["changes_count"]
        except Exception:
            for path, backup in reversed(done):
                shutil.copy2(backup, path)
            raise
        return {
            "backup_file": done[0][1],
            "backup_files": [backup for _, backup in done],
            "files_modified": [str(path) for path, _ in done],
            "patch_applied": True,
            "changes_count": changes,
        }

    def validate_vbscript_structure_text(self, text: str) -> Dict[str, Any]:
        checks = {
            "Function": len(re.findall(r"^\s*Function\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End Function": len(re.findall(r"^\s*End\s+Function\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "Sub": len(re.findall(r"^\s*Sub\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End Sub": len(re.findall(r"^\s*End\s+Sub\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "If": len(re.findall(r"^\s*If\b.*\bThen\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End If": len(re.findall(r"^\s*End\s+If\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "Select Case": len(re.findall(r"^\s*Select\s+Case\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End Select": len(re.findall(r"^\s*End\s+Select\b", text, flags=re.IGNORECASE | re.MULTILINE)),
        }
        warnings = []
        for left, right in (
            ("Function", "End Function"),
            ("Sub", "End Sub"),
            ("If", "End If"),
            ("Select Case", "End Select"),
        ):
            if checks[left] != checks[right]:
                warnings.append(f"Structural mismatch detected: {left} count ({checks[left]}) != {right} count ({checks[right]}).")
        return {"counts": checks, "warnings": warnings}

    def validate_vbscript_structure(self, file_path: Path) -> Dict[str, Any]:
        text, _ = self._read_text_with_encoding(file_path)
        return self.validate_vbscript_structure_text(text)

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

    def _normalize_newlines(self, text: str) -> str:
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def _restore_newlines(self, text: str, newline: str) -> str:
        if newline == "\r\n":
            return text.replace("\r\n", "\n").replace("\n", "\r\n")
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def _get_newline_style(self, text: str) -> str:
        return "\r\n" if "\r\n" in text else "\n"

    def _find_flexible_match(self, file_text: str, old_code: str) -> Tuple[int, int, int]:
        normalized_file = self._normalize_newlines(file_text)
        normalized_old = self._normalize_newlines(old_code)

        if not normalized_old.strip():
            return -1, -1, 0

        exact_start = normalized_file.find(normalized_old)
        if exact_start >= 0:
            exact_end = exact_start + len(normalized_old)
            if normalized_file.find(normalized_old, exact_start + 1) >= 0:
                return exact_start, exact_end, 2
            return exact_start, exact_end, 1

        file_lines = normalized_file.splitlines()
        old_lines = [line.strip() for line in normalized_old.splitlines() if line.strip()]
        if not old_lines:
            return -1, -1, 0

        normalized_old_lines = [" ".join(line.split()) for line in old_lines]
        matches: List[Tuple[int, int]] = []

        for start in range(len(file_lines)):
            candidate_lines: List[str] = []
            candidate_positions: List[int] = []
            for line_index in range(start, len(file_lines)):
                line = file_lines[line_index]
                if not line.strip():
                    continue
                candidate_lines.append(" ".join(line.strip().split()))
                candidate_positions.append(line_index)
                if len(candidate_lines) == len(normalized_old_lines):
                    if candidate_lines == normalized_old_lines:
                        matches.append((candidate_positions[0], candidate_positions[-1]))
                    break

        if len(matches) == 1:
            line_start, line_end = matches[0]
            line_offsets: List[int] = []
            cursor = 0
            for line in file_lines:
                line_offsets.append(cursor)
                cursor += len(line) + 1

            start = line_offsets[line_start]
            end = line_offsets[line_end] + len(file_lines[line_end])
            return start, end, 1

        compact_old = "".join(normalized_old.split())
        compact_chars: List[str] = []
        compact_positions: List[int] = []

        for original_index, char in enumerate(normalized_file):
            if char.isspace():
                continue
            compact_chars.append(char)
            compact_positions.append(original_index)

        compact_file = "".join(compact_chars)
        compact_matches: List[int] = []
        search_from = 0

        while True:
            compact_start = compact_file.find(compact_old, search_from)
            if compact_start < 0:
                break
            compact_matches.append(compact_start)
            search_from = compact_start + 1

        if len(compact_matches) != 1:
            return -1, -1, len(compact_matches)

        compact_start = compact_matches[0]
        compact_end = compact_start + len(compact_old) - 1
        if compact_end >= len(compact_positions):
            return -1, -1, 0

        return compact_positions[compact_start], compact_positions[compact_end] + 1, 1
def run_code_development(state: AgentState) -> Dict[str, Any]:
    agent = CodingAgent()
    return agent.execute(state)

if __name__ == '__main__':

    repo_root = "C:\\Users\\2000207829\\Downloads\\jira-agent-main\\jira-agent-main\\backend\\app\\test_file\\"

    state = {
    "code_analysis_report": {
        "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
        "repo_root": r"C:\Users\2000207829\Downloads\jira-agent-main\jira-agent-main\backend\app\test_file",
        "code_change_required": True,

        "likely_files": [
            {
                "file": "list_com.inc",
                "line_range": "4314-4316",
                "score": 1.0,
                "keywords": [
                    "strTotalSLAC",
                    "sSlac",
                    "CInt",
                    "SLAC",
                    "conversion"
                ],
                "reason": "The SLAC value is converted using CInt, whose range can overflow for large SLAC totals."
            }
        ],

        "single_problem_file": {
            "snippet": "strTotalSLAC = strTotalSLAC + CInt(sSlac)",
            "code_fix_suggestion": (
                "Replace the CInt conversion with a suitable larger numeric "
                "conversion so accumulated SLAC values do not overflow. "
                "Use CLng when the numeric value is within the VBScript "
                "Long range. Preserve the existing IF block and only change "
                "the numeric conversion."
            ),
            "route_decision": "code_development"
        },

        "summary": "Large SLAC values cause a numeric conversion overflow",
        "description": (
            "The code converts sSlac to an integer with CInt before "
            "adding it to strTotalSLAC."
        ),
        "affected_area": "list_com.inc",
        "issue_type": "functional",
        "expected_behavior": (
            "SLAC values should be added correctly when they exceed "
            "the CInt range."
        ),
        "actual_behavior": (
            "CInt raises a conversion or overflow error for large "
            "numeric string values."
        ),
        "symptoms": [
            "SLAC total conversion fails",
            "Numeric overflow occurs",
            "The house total processing stops or returns an error"
        ],
        "Observations": [
            "The defect is in the HAWB SLAC accumulation block.",
            "CInt is a 16-bit integer conversion in VBScript.",
            "The accumulated value is stored in strTotalSLAC."
        ],
        "root_cause_analysis": {
            "likely_root_cause": (
                "CInt is unsuitable for the expected SLAC value range "
                "and can overflow before the addition is completed."
            )
        },
        "key_findings": [
            "sSlac is first obtained as a string.",
            "CInt converts sSlac into a restricted integer type.",
            "The value is accumulated in strTotalSLAC.",
            "A larger VBScript numeric conversion is required."
        ],
        "recommended_action": {
            "primary_recommendation": (
                "Replace CInt(sSlac) with CLng(sSlac) if the value fits "
                "within the VBScript Long range."
            )
        },
        "screen_context": {
            "raw_text": "HAWB SLAC totals",
            "screen_names": ["AWB / House AWB information"],
            "section_names": ["FIS135", "HAWB SLAC totals"],
            "tokens": ["HAWB", "SLAC", "sSlac", "strTotalSLAC"]
        },
        "decision": {
            "app_functionality_status": "affected",
            "expected_behavior_match": False,
            "decision_reason": (
                "Large string values are incorrectly processed through "
                "the CInt numeric conversion."
            )
        }
        
    }
}
    try:
        with open('app/test_file/test_report.txt', 'w') as f:
            result = run_code_development(state)
            print(result)
            print("Status:", result["status"])
            print("Error:", result["error"])
            print("Summary:", result["code_patch"]["summary"])
            print("Risk:", result["code_patch"]["risk"])
            print("\nDIFF:\n", result["diff"])
            print("\nVALIDATION:\n", result["structural_validation"])

            f.write('\n'+"="*50)
            f.write("\nTest Case Scenarios\n")
            f.write("="*50+'\n')
            f.write("State:\n")
            f.write(json.dumps(state, indent=2, default=str))
            f.write('\n'+"="*50+'\n')
            f.write("Result:\n")
            f.write(json.dumps(result, indent=2, default=str))

            choice = input('Can I apply the patch?[Y/N]' )
            if choice.upper() == 'Y':
                agent = CodingAgent()
                patch = PatchProposal.model_validate(result["patch"])
                target = Path(result["code_patch"]["patched_files"][0]["file_path"])
                f.write('\n'+'='*50+'\n')
                f.write("Patch\n")
                f.write(json.dumps(patch, indent=2, default=str))
                print(agent.apply_patch(target, patch))
            else:
                print("No working.")
    except Exception as e:
        print(e)