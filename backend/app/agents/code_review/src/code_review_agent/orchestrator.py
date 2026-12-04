from __future__ import annotations

import json
from pathlib import Path

from code_review_agent.analyzers.static_analyzer import StaticAnalyzer
from code_review_agent.config import DEFAULT_GEMINI_MODEL, get_gemini_config
from code_review_agent.models import (
    ChangedRegionResult,
    Confidence,
    Finding,
    LLMAnalysis,
    LLMReviewResult,
    LLMUsage,
    ReviewInput,
    ReviewReport,
    StandardsAnalysis,
    TicketAlignment,
)
from code_review_agent.prompt_builder import SYSTEM_PROMPT, build_user_prompt
from code_review_agent.providers.gemini_provider import GeminiProvider, GeminiProviderError
from pydantic import ValidationError


class CodeReviewOrchestrator:
    def __init__(
        self,
        gemini_api_key: str = "",
        gemini_model: str = DEFAULT_GEMINI_MODEL,
        project_root: Path | None = None,
        *,
        api_key: str | None = None,
    ) -> None:
        resolved_api_key, resolved_model = get_gemini_config(
            api_key if api_key is not None else gemini_api_key,
            gemini_model,
        )
        self.project_root = project_root or Path(__file__).resolve().parents[2]
        self.provider = GeminiProvider(resolved_api_key, resolved_model) if resolved_api_key else None

    def review(self, review_input: ReviewInput) -> ReviewReport:
        region = review_input.changed_region
        extension = Path(region.file).suffix.lower()

        static_analyzer = StaticAnalyzer(review_input.coding_standards_profile)
        static_findings = static_analyzer.analyze(region.file, region.after_code)

        profile = self._load_profile(review_input.coding_standards_profile)
        critical_static = [finding for finding in static_findings if finding.severity == "CRITICAL"]

        llm_result: LLMReviewResult | None = None
        llm_findings: list[Finding] = []
        llm_usage = LLMUsage(provider="gemini", model=self.provider.model if self.provider else "")
        provider_error = ""

        missing_input: list[str] = []
        if not review_input.ticket.summary.strip() and not review_input.ticket.description.strip():
            missing_input.append("ticket summary or description")
        if not region.after_code.strip():
            missing_input.append("Developed_code")
        if not region.file.strip():
            missing_input.append("affected file")

        if missing_input:
            provider_error = "Insufficient input: missing " + ", ".join(missing_input)
        elif critical_static:
            provider_error = "LLM skipped because critical deterministic findings require FAIL"
        elif not self.provider:
            provider_error = "GEMINI_API_KEY is not configured"
        else:
            prompt = build_user_prompt(review_input, static_findings, profile)
            estimated_prompt_tokens = max(1, (len(SYSTEM_PROMPT) + len(prompt)) // 4)
            try:
                raw, usage_data, usage_message = self.provider.generate(SYSTEM_PROMPT, prompt)
                llm_result = LLMReviewResult.model_validate(raw)
                llm_findings = self._normalize_llm_findings(llm_result.findings, region.file, llm_result.confidence)

                if llm_result.summary and not llm_findings:
                    llm_findings.append(Finding(
                        severity="MEDIUM",
                        category="general",
                        title="LLM correctness and security analysis",
                        description=llm_result.summary,
                        file=region.file or None,
                        line=region.line_start or None,
                        recommendation="Review the LLM summary and the deterministic findings before merge.",
                        source="llm",
                        confidence=llm_result.confidence / 100,
                    ))

                if usage_data and any(usage_data.values()):
                    llm_usage = LLMUsage(
                        provider="gemini",
                        model=self.provider.model,
                        prompt_tokens=int(usage_data.get("promptTokens", 0)),
                        completion_tokens=int(usage_data.get("completionTokens", 0)),
                        total_tokens=int(usage_data.get("totalTokens", 0)),
                        usage_available=True,
                        source="provider",
                    )
                else:
                    llm_usage = LLMUsage(
                        provider="gemini",
                        model=self.provider.model,
                        prompt_tokens=estimated_prompt_tokens,
                        usage_available=False,
                        source="estimated",
                    )
                    provider_error = usage_message
            except GeminiProviderError as exc:
                provider_error = str(exc)
                llm_usage = LLMUsage(
                    provider="gemini",
                    model=self.provider.model,
                    prompt_tokens=estimated_prompt_tokens,
                    usage_available=False,
                    source="estimated",
                )
            except ValidationError as exc:
                provider_error = "LLM response failed schema validation: " + "; ".join(
                    f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                    for error in exc.errors(include_url=False)
                )
            except Exception as exc:
                provider_error = f"LLM response processing failed: {type(exc).__name__}: {exc}"

        standards_analysis = StandardsAnalysis(
            profile=review_input.coding_standards_profile,
            blocking_findings=len(critical_static),
            findings=static_findings,
        )

        all_findings = self._deduplicate(static_findings + llm_findings)
        overall, issue_addressed, root_cause_resolved, change_status, reason = self._determine_result(
            critical_static, llm_result, provider_error,
        )

        if llm_result:
            confidence_score = llm_result.confidence
            llm_reasoning = [llm_result.summary] if llm_result.summary else ["The Gemini semantic review completed."]
        else:
            confidence_score = 60 if critical_static else 30
            llm_reasoning = [reason]

        if static_findings:
            llm_reasoning.insert(0, f"{len(static_findings)} deterministic standards finding(s) were analyzed.")

        llm_analysis = LLMAnalysis(
            provider="gemini",
            model=self.provider.model if self.provider else "",
            executed=llm_result is not None,
            summary=llm_result.summary if llm_result else "",
            confidence=llm_result.confidence if llm_result else 0,
            reasoning=llm_reasoning,
            findings=llm_findings,
        )

        ready = overall in {"PASS", "PASS_WITH_COMMENTS"}
        summary = llm_result.summary if llm_result and llm_result.summary else reason

        return ReviewReport(
            ticket_id=review_input.ticket.id,
            overall_result=overall,
            confidence=Confidence(score=max(0, min(100, confidence_score)), reasoning=llm_reasoning[:4]),
            summary=summary,
            ticket_alignment=TicketAlignment(
                issue_addressed=issue_addressed,
                root_cause_resolved=root_cause_resolved,
                acceptance_criteria_provided=False,
            ),
            changed_region=ChangedRegionResult(
                file=region.file,
                extension=extension,
                function=region.function,
                line_start=region.line_start,
                line_end=region.line_end,
                change_status=change_status,
            ),
            standards_analysis=standards_analysis,
            review_findings=llm_findings,
            llm_usage=llm_usage,
            llm_analysis=llm_analysis,
            llm_provider_error=provider_error,
            ready_for_merge=ready,
            final_decision_reason=reason,
        )

    def _load_profile(self, profile_name: str) -> dict:
        path = self.project_root / "standards" / f"{profile_name}.json"
        if not path.exists():
            return {"profile": profile_name, "languageRules": {}}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"profile": profile_name, "languageRules": {}}

    def _normalize_llm_findings(self, raw_findings: list[dict], file_path: str, default_confidence: int = 0) -> list[Finding]:
        result: list[Finding] = []
        for item in raw_findings:
            try:
                line = item.get("line")
                confidence = item.get("confidence")
                normalized_confidence: float | None = None
                if isinstance(confidence, (int, float)):
                    normalized_confidence = float(confidence) if float(confidence) <= 1 else float(confidence) / 100
                    normalized_confidence = max(0.0, min(1.0, normalized_confidence))
                elif default_confidence:
                    normalized_confidence = max(0.0, min(1.0, default_confidence / 100))

                result.append(Finding(
                    severity=item.get("severity", "MEDIUM"),
                    category=item.get("category", "general"),
                    title=str(item.get("title", "LLM review finding")),
                    description=str(item.get("description", "")),
                    file=str(item.get("file", file_path)),
                    line=int(line) if isinstance(line, int) else None,
                    recommendation=item.get("recommendation"),
                    source="llm",
                    confidence=normalized_confidence,
                ))
            except Exception:
                continue
        return result

    def _deduplicate(self, findings: list[Finding]) -> list[Finding]:
        unique: dict[tuple[str, str, str | None, int | None], Finding] = {}
        for finding in findings:
            key = (finding.severity, finding.title, finding.file, finding.line)
            unique.setdefault(key, finding)
        return list(unique.values())

    def _determine_result(
        self,
        critical_static: list[Finding],
        llm_result: LLMReviewResult | None,
        provider_error: str,
    ) -> tuple[str, bool, bool, str, str]:
        if critical_static:
            title = critical_static[0].title
            return "FAIL", False, False, "INCORRECT", f"Fail: critical deterministic finding - {title}."

        if provider_error.startswith("Insufficient input:"):
            return "INSUFFICIENT_INPUT", False, False, "UNASSESSABLE", provider_error

        if llm_result is not None:
            critical_llm = [finding for finding in llm_result.findings if finding.get("severity") == "CRITICAL"]
            if critical_llm:
                finding = critical_llm[0]
                title = str(finding.get("title") or "Critical security vulnerability")
                description = str(finding.get("description") or "The LLM identified a critical security vulnerability.")
                return "FAIL", llm_result.issue_addressed, llm_result.root_cause_resolved, "INCORRECT", f"Fail: critical LLM security finding - {title}. {description}"

        if llm_result is None:
            if provider_error:
                return "REVIEW_INCOMPLETE", False, False, "UNASSESSABLE", f"Review incomplete: {provider_error}."
            return "REVIEW_INCOMPLETE", False, False, "UNASSESSABLE", "Review incomplete: Gemini did not return a result."

        if llm_result.change_status == "INCORRECT" or not llm_result.issue_addressed:
            return "FAIL", llm_result.issue_addressed, llm_result.root_cause_resolved, llm_result.change_status, "Fail: the modified code does not address the ticket issue."

        if llm_result.change_status == "PARTIAL" or not llm_result.root_cause_resolved:
            return "PASS_WITH_COMMENTS", llm_result.issue_addressed, llm_result.root_cause_resolved, llm_result.change_status, "Pass with comments: the fix appears partial or may need additional implementation."

        if llm_result.change_status == "UNASSESSABLE":
            return "INSUFFICIENT_INPUT", llm_result.issue_addressed, llm_result.root_cause_resolved, llm_result.change_status, "Insufficient input: the evidence does not support a confident pass or fail."

        has_llm_issues = any(finding.severity in {"CRITICAL", "HIGH", "MEDIUM", "LOW"} for finding in llm_result.findings)
        if has_llm_issues:
            return "PASS_WITH_COMMENTS", True, llm_result.root_cause_resolved, "CORRECT", "Pass with comments: the fix is correct but non-blocking findings remain."

        return "PASS", True, llm_result.root_cause_resolved, "CORRECT", "Pass: the modified code addresses the ticket issue and no blocking findings remain."
