"""Producing a patch proposal, from checked fixes or from the model."""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.agents.code_development.models import PatchChange, PatchProposal
from app.llm.provider import build_chat_model, get_provider, resolve_model
from app.llm.retry import call_with_retry
from app.llm.usage import normalize_llm_usage


class PatchGenerationMixin:
    def _zero_usage(self) -> Dict[str, Any]:
        """Usage that is known to be zero: no call made yet, and nothing left over from an earlier run."""
        return normalize_llm_usage(
            {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "call_count": 0,
             "usage_available": True, "source": "provider"},
            provider=(os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "unknown"),
            model=os.getenv("LLM_MODEL", ""))

    def _sum_usage(self, parts: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not parts:
            return self._zero_usage()
        total = {key: sum(int(p.get(key) or 0) for p in parts) for key in ("input_tokens", "output_tokens", "total_tokens")}
        total["call_count"] = sum(int(p.get("call_count") or 1) for p in parts)
        total["usage_available"] = all(p.get("usage_available", True) for p in parts)
        total["source"] = parts[-1].get("source", "provider")
        return normalize_llm_usage(total, provider=str(parts[-1].get("provider") or "unknown"),
                                   model=str(parts[-1].get("model") or ""))

    def patch_from_fix(self, lines: List[str], fix: Dict[str, Any], report: Dict[str, Any],
                       ticket_id: Optional[str] = None,
                       target_file: Optional[Path] = None) -> PatchProposal:
        """One replace change from a checked fix (see patch_from_fixes)."""
        return self.patch_from_fixes(lines, [fix], report, ticket_id=ticket_id, target_file=target_file)

    def patch_from_fixes(self, lines: List[str], fixes: List[Dict[str, Any]], report: Dict[str, Any],
                         ticket_id: Optional[str] = None,
                         target_file: Optional[Path] = None) -> PatchProposal:
        """One patch for a file from its checked fixes, with one replace change per fix.

        Each change is widened with neighbouring lines until it is unique in the file. Changes
        whose widened regions touch or overlap are merged into one, so the changes never overlap.
        """
        edits: List[Tuple[int, int, List[str], Dict[str, Any]]] = []
        for fix in sorted(fixes, key=lambda f: int(f["start_line"])):
            start, end = int(fix["start_line"]), int(fix["end_line"])
            expected = [line.rstrip() for line in str(fix.get("old_code") or "").splitlines()]
            if [line.rstrip() for line in lines[start - 1:end]] != expected:
                raise ValueError(f"The file no longer matches what code analysis saw at {fix.get('file')}:{start}-{end}.")
            if edits and start <= edits[-1][1]:
                raise ValueError(f"The fixes at {fix.get('file')}:{edits[-1][0]}-{edits[-1][1]} and {start}-{end} overlap.")
            edits.append((start, end, str(fix.get("new_code") or "").splitlines(), fix))

        whole = "\n".join(lines)
        regions: List[List[Any]] = []  # [first index, last index (exclusive), edits inside]
        for start, end, new_lines, fix in edits:
            for pad in range(0, 6):
                first, last = max(0, start - 1 - pad), min(len(lines), end + pad)
                old = "\n".join(lines[first:last])
                new = "\n".join(lines[first:start - 1] + new_lines + lines[end:last])
                if old.strip() and new.strip() and whole.count(old) == 1:
                    break
            else:
                raise ValueError(f"The fix at {fix.get('file')}:{start}-{end} cannot be made into a unique patch.")
            if regions and first <= regions[-1][1]:
                regions[-1][1] = max(regions[-1][1], last)
                regions[-1][2].append((start, end, new_lines))
            else:
                regions.append([first, last, [(start, end, new_lines)]])

        changes: List[PatchChange] = []
        for first, last, inside in regions:
            rebuilt, cursor = [], first
            for start, end, new_lines in inside:
                rebuilt += lines[cursor:start - 1] + new_lines
                cursor = end
            rebuilt += lines[cursor:last]
            # A region that contains a unique piece is itself unique.
            changes.append(PatchChange(operation="replace", old_code="\n".join(lines[first:last]),
                                       new_code="\n".join(rebuilt)))

        root_cause = report.get("root_cause")
        reason = (root_cause.get("reason") if isinstance(root_cause, dict) else "") or ""
        whys = list(dict.fromkeys(str(f.get("why")).strip() for _, _, _, f in edits if f.get("why")))
        syntaxes = {str(f.get("syntax", "not checked")) for _, _, _, f in edits}
        proposal = PatchProposal(
            summary="; ".join(whys) or reason or "Apply the checked fix from code analysis.",
            risk=f"Checked against the file: old_code matched once per change, syntax {', '.join(sorted(syntaxes))}.",
            changes=changes,
        )
        if ticket_id and target_file is not None:
            proposal = self._annotate_ticket_marker(target_file, proposal, ticket_id)
        return proposal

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
        other_changes: str = "",
        optional: bool = False,
    ) -> str:
        language = self.language_of(file_path)
        description = {
            "classic-asp": "a legacy Classic ASP (VBScript) file",
            "vbscript": "a legacy VBScript file",
        }.get(language.name, f"a {language.name} source file" if language.name != "unknown" else "a source file")
        return (
            f"You are editing {description}.\n"
            "Generate the smallest safe replacement patch. Do not rewrite the full file.\n"
            f"Ticket ID: {ticket_id}\n"
            f"Target File: {file_path}\n"
            f"Likely file data: {json.dumps(likely_file, ensure_ascii=False)}\n"
            + self._problem_context(analysis_report, str(likely_file.get("file") or ""))
            + (
                "Changes in the other files of this same fix. Keep names, parameters and data consistent "
                f"with them; do not repeat them here.\n{other_changes}\n"
                if other_changes else ""
            )
            + (
                "This file was cited as evidence, but no edit was suggested for it. If it needs no change, "
                "return an empty changes list.\n"
                if optional else ""
            )
            + (
                "Recommended fix from code analysis. It is a recommendation, not the answer: check it against the "
                "code, and write the correct fix yourself. It may be incomplete or wrong.\n"
                f"{code_fix_suggestion}\n"
                if str(code_fix_suggestion or "").strip() else
                "Code analysis located the problem but recommended no fix: work the fix out from the problem "
                "and the code.\n"
            ) + (
                "Extra guidance from the person reviewing the analysis. Follow it where it fits the code; "
                "it never overrides the rules below.\n"
                f"{str(analysis_report.get('user_guidance')).strip()}\n"
                if str(analysis_report.get("user_guidance") or "").strip() else ""
            ) +
            f"Place(s) to fix, as located by code analysis:\n{snippet}\n"
            "Current Code Context:\n" + "\n".join(context_lines) + "\n"
            "Nearest Function/Sub Block:\n" + "\n".join(function_block) + "\n"
            "Required output: exactly one JSON object matching PatchProposal with summary, risk, and changes[].\n"
            "The changes array contains one replace change per separate edit: usually one, more only when "
            "the fix needs edits in different places of this file. Changes must not overlap.\n"
            "Each change must use operation=replace and contain exact source text in old_code, "
            "which must occur exactly once in the file.\n"
            "Preserve the original indentation and newline style; do not reformat surrounding code.\n"
            "If old_code is indented, new_code must use the same indentation level and structure.\n"
            "Do not add ticket comments to the code; they are added automatically where the file allows it.\n"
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

    def _build_langchain_model(self, model_override: Optional[str] = None) -> Any:
        provider = get_provider()
        return build_chat_model(
            model_override=model_override if provider == "gemini" else None,
            temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.1")),
            max_retries=1,
        )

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
        """Ask the model for a patch; a busy provider is retried, then the backup model is used."""
        del ticket_id, target_file, likely_file, single_problem, context_lines, function_block
        return call_with_retry(
            lambda model: self._generate_patch_once(patch_prompt, model), "Code Development Agent"
        )

    def _generate_patch_once(self, patch_prompt: str, model_override: Optional[str] = None) -> PatchProposal:
        llm = self._build_langchain_model(model_override)
        provider = get_provider()
        model_name = resolve_model(provider, model_override)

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
                    self.last_llm_usage = normalize_llm_usage(
                        raw_response, provider=provider, model=model_name
                    )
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
            self.last_llm_usage = normalize_llm_usage(
                response, provider=provider, model=model_name
            )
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
