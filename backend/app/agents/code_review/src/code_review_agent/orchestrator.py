from __future__ import annotations

import json
import os
from pathlib import Path

from code_review_agent.analyzers.static_analyzer import StaticAnalyzer
from code_review_agent.config import get_llm_config
from code_review_agent.models import (
    ChangedRegionResult,
    Confidence,
    Finding,
    FileReviewResult,
    LLMAnalysis,
    LLMReviewResult,
    LLMUsage,
    ReviewInput,
    ReviewReport,
    StandardsAnalysis,
    TicketAlignment,
)
from code_review_agent.prompt_builder import SYSTEM_PROMPT, build_multi_file_user_prompt, build_user_prompt
from code_review_agent.providers.gemini_provider import (
    GeminiProvider,
    GeminiProviderError,
    LLMProviderError,
)
from pydantic import ValidationError


BLOCKING_SEVERITIES = {"HIGH", "CRITICAL"}


class CodeReviewOrchestrator:
    def __init__(
        self,
        gemini_api_key: str = "",
        gemini_model: str | None = None,
        project_root: Path | None = None,
        *,
        api_key: str | None = None,
        provider: str | None = None,
        model: str | None = None,
    ) -> None:
        resolved_provider, resolved_api_key, resolved_model = get_llm_config(
            api_key if api_key is not None else gemini_api_key,
            model if model is not None else gemini_model,
            provider,
        )
        if provider:
            resolved_provider = provider.strip().lower()
            resolved_provider = "azure" if resolved_provider in {"azure_openai", "azure-openai"} else resolved_provider
        self.project_root = project_root or Path(__file__).resolve().parents[2]
        self.provider_name = resolved_provider
        self.provider = (
            GeminiProvider(
                resolved_api_key,
                resolved_model,
                response_schema=LLMReviewResult,
                provider=resolved_provider,
            )
            if resolved_api_key
            else None
        )

    def review(self, review_input: ReviewInput) -> ReviewReport:
        regions = review_input.changed_regions or [review_input.changed_region]
        if not regions:
            return self._review_region(review_input, review_input.changed_region)
        if len(regions) == 1:
            region = regions[0]
            return self._review_region(review_input.model_copy(update={"changed_region": region}), region)
        if len(regions) > 1:
            return self._review_multiple_regions(review_input, regions)

        reports: list[ReviewReport] = []
        for region in regions:
            region_input = review_input.model_copy(update={"changed_region": region})
            reports.append(self._review_region(region_input, region))

        def result_priority(result: str) -> int:
            return {
                "PASS": 1,
                "PASS_WITH_COMMENTS": 2,
                "INSUFFICIENT_INPUT": 3,
                "REVIEW_INCOMPLETE": 4,
                "FAIL": 5,
            }.get(result, 0)

        highest = max(reports, key=lambda item: result_priority(item.overall_result))
        all_static = self._deduplicate([
            finding
            for report in reports
            for finding in report.standards_analysis.findings
        ])
        all_llm = self._deduplicate([
            finding
            for report in reports
            for finding in report.review_findings
        ])

        llm_summaries = [report.llm_analysis.summary for report in reports if report.llm_analysis.summary]
        reasons = [report.final_decision_reason for report in reports]
        provider_errors = [report.llm_provider_error for report in reports if report.llm_provider_error]
        confidence_scores = [report.confidence.score for report in reports]

        llm_findings = [finding for report in reports for finding in report.llm_analysis.findings]
        llm_usage = LLMUsage(
            provider=reports[0].llm_usage.provider or self.provider_name,
            model=reports[0].llm_usage.model,
            prompt_tokens=sum(report.llm_usage.prompt_tokens for report in reports),
            completion_tokens=sum(report.llm_usage.completion_tokens for report in reports),
            total_tokens=sum(report.llm_usage.total_tokens for report in reports),
            usage_available=any(report.llm_usage.usage_available for report in reports),
            source="provider" if any(report.llm_usage.source == "provider" for report in reports) else "estimated",
        )

        first = reports[0]
        overall = highest.overall_result
        change_status = "CORRECT"
        issue_addressed = all(report.ticket_alignment.issue_addressed for report in reports)
        root_cause_resolved = all(report.ticket_alignment.root_cause_resolved for report in reports)
        reason = highest.final_decision_reason

        if any(item.overall_result == "FAIL" for item in reports):
            overall = "FAIL"
            change_status = "INCORRECT"
            issue_addressed = any(item.issue_addressed for item in llm_findings) if llm_findings else issue_addressed
            root_cause_resolved = all(item.root_cause_resolved for item in llm_findings) if llm_findings else root_cause_resolved
            reason = "Fail: at least one changed file was INCORRECT or contains a high- or critical-severity finding."
        elif any(item.overall_result == "INSUFFICIENT_INPUT" for item in reports):
            overall = "INSUFFICIENT_INPUT"
            change_status = "UNASSESSABLE"
            reason = "Insufficient input: at least one changed file was not confidently assessable."
        elif any(item.overall_result == "PASS_WITH_COMMENTS" for item in reports) and overall == "PASS":
            overall = "PASS_WITH_COMMENTS"
            reason = "Pass with comments: at least one changed file has comments or partial implementation."

        return ReviewReport(
            ticket_id=review_input.ticket.id,
            overall_result=overall,
            confidence=Confidence(
                score=round(sum(confidence_scores) / len(confidence_scores)),
                reasoning=[summary for summary in llm_summaries[:4]] or reasons[:4],
            ),
            summary="\n".join(llm_summaries) if llm_summaries else highest.final_decision_reason,
            ticket_alignment=TicketAlignment(
                issue_addressed=issue_addressed,
                root_cause_resolved=root_cause_resolved,
                acceptance_criteria_provided=False,
            ),
            changed_region=first.changed_region,
            standards_analysis=StandardsAnalysis(
                profile=review_input.coding_standards_profile,
                blocking_findings=sum(report.standards_analysis.blocking_findings for report in reports),
                findings=all_static,
            ),
            review_findings=all_llm,
            llm_usage=llm_usage,
            llm_analysis=LLMAnalysis(
                provider=first.llm_usage.provider or self.provider_name,
                model=first.llm_usage.model,
                executed=any(report.llm_analysis.executed for report in reports),
                summary="\n".join(llm_summaries),
                confidence=round(sum(report.llm_analysis.confidence for report in reports) / len(reports)),
                reasoning=reasons[:4],
                findings=self._deduplicate(llm_findings),
            ),
            llm_provider_error=" | ".join(provider_errors),
            ready_for_merge=highest.overall_result in {"PASS", "PASS_WITH_COMMENTS"},
            final_decision_reason=" | ".join(reasons),
        )

    def _review_region(self, review_input: ReviewInput, region: object) -> ReviewReport:
        region = review_input.changed_region
        extension = Path(region.file).suffix.lower()

        static_analyzer = StaticAnalyzer(review_input.coding_standards_profile)
        static_findings = static_analyzer.analyze(region.file, region.after_code)

        profile = self._load_profile(review_input.coding_standards_profile)
        critical_static = [finding for finding in static_findings if finding.severity == "CRITICAL"]
        blocking_static = [finding for finding in static_findings if finding.severity in BLOCKING_SEVERITIES]

        llm_result: LLMReviewResult | None = None
        llm_findings: list[Finding] = []
        llm_usage = LLMUsage(
            provider=self.provider_name,
            model=self.provider.model if self.provider else "",
        )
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
            provider_error = f"{self.provider_name.upper()} API key is not configured"
        else:
            prompt = build_user_prompt(review_input, static_findings, profile)
            estimated_prompt_tokens = max(1, (len(SYSTEM_PROMPT) + len(prompt)) // 4)
            try:
                raw, usage_data, usage_message = self.provider.generate(SYSTEM_PROMPT, prompt)
                normalized_raw = self._normalize_review_response(raw)
                llm_result = LLMReviewResult.model_validate(normalized_raw)
                llm_findings = self._normalize_llm_findings(llm_result.findings, region.file, llm_result.confidence)

                if usage_data and any(usage_data.values()):
                    llm_usage = LLMUsage(
                        provider=self.provider_name,
                        model=self.provider.model,
                        prompt_tokens=int(usage_data.get("promptTokens", 0)),
                        completion_tokens=int(usage_data.get("completionTokens", 0)),
                        total_tokens=int(usage_data.get("totalTokens", 0)),
                        usage_available=True,
                        source="provider",
                    )
                else:
                    llm_usage = LLMUsage(
                        provider=self.provider_name,
                        model=self.provider.model,
                        prompt_tokens=estimated_prompt_tokens,
                        usage_available=False,
                        source="estimated",
                    )
                    provider_error = usage_message
            except (GeminiProviderError, LLMProviderError) as exc:
                provider_error = str(exc)
                llm_usage = LLMUsage(
                    provider=self.provider_name,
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
            blocking_findings=len(blocking_static),
            findings=static_findings,
        )

        all_findings = self._deduplicate(static_findings + llm_findings)
        overall, issue_addressed, root_cause_resolved, change_status, reason = self._determine_result(
            static_findings, llm_result, provider_error,
        )

        if llm_result:
            confidence_score = llm_result.confidence
            llm_reasoning = [llm_result.summary] if llm_result.summary else ["The semantic review completed."]
        else:
            confidence_score = 60 if blocking_static else 30
            llm_reasoning = [reason]

        if static_findings:
            llm_reasoning.insert(0, f"{len(static_findings)} deterministic standards finding(s) were analyzed.")

        llm_analysis = LLMAnalysis(
            provider=self.provider_name,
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
                file=self._display_review_file(region.file),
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

    def _review_multiple_regions(self, review_input: ReviewInput, regions: list) -> ReviewReport:
        static_analyzer = StaticAnalyzer(review_input.coding_standards_profile)
        static_findings = []
        for region in regions:
            static_findings.extend(static_analyzer.analyze(region.file, region.after_code))
        static_findings = self._deduplicate(static_findings)

        critical_static = [finding for finding in static_findings if finding.severity == "CRITICAL"]
        blocking_static = [finding for finding in static_findings if finding.severity in BLOCKING_SEVERITIES]
        profile = self._load_profile(review_input.coding_standards_profile)

        llm_result: LLMReviewResult | None = None
        llm_findings: list[Finding] = []
        llm_usage = LLMUsage(
            provider=self.provider_name,
            model=self.provider.model if self.provider else "",
        )
        provider_error = ""

        missing_input: list[str] = []
        if not review_input.ticket.summary.strip() and not review_input.ticket.description.strip():
            missing_input.append("ticket summary or description")
        empty_regions = [region.file or f"region-{index + 1}" for index, region in enumerate(regions)
                         if not region.after_code.strip() or not region.file.strip()]
        if empty_regions:
            missing_input.append("Developed_code or affected file: " + ", ".join(empty_regions))

        if missing_input:
            provider_error = "Insufficient input: missing " + "; ".join(missing_input)
        elif critical_static:
            provider_error = "LLM skipped because critical deterministic findings require FAIL"
        elif not self.provider:
            provider_error = f"{self.provider_name.upper()} API key is not configured"
        else:
            prompt = build_multi_file_user_prompt(review_input, static_findings, profile)
            estimated_prompt_tokens = max(1, (len(SYSTEM_PROMPT) + len(prompt)) // 4)
            try:
                raw, usage_data, usage_message = self.provider.generate(SYSTEM_PROMPT, prompt)
                normalized_raw = self._normalize_review_response(raw, regions)
                llm_result = LLMReviewResult.model_validate(normalized_raw)
                llm_findings = self._normalize_llm_findings(
                    llm_result.findings,
                    regions[0].file,
                    llm_result.confidence,
                )

                if usage_data and any(usage_data.values()):
                    llm_usage = LLMUsage(
                        provider=self.provider_name,
                        model=self.provider.model,
                        prompt_tokens=int(usage_data.get("promptTokens", 0)),
                        completion_tokens=int(usage_data.get("completionTokens", 0)),
                        total_tokens=int(usage_data.get("totalTokens", 0)),
                        usage_available=True,
                        source="provider",
                    )
                else:
                    llm_usage = LLMUsage(
                        provider=self.provider_name,
                        model=self.provider.model,
                        prompt_tokens=estimated_prompt_tokens,
                        usage_available=False,
                        source="estimated",
                    )
                    provider_error = usage_message
            except (GeminiProviderError, LLMProviderError) as exc:
                provider_error = str(exc)
                llm_usage = LLMUsage(
                    provider=self.provider_name,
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
            blocking_findings=len(blocking_static),
            findings=static_findings,
        )
        overall, issue_addressed, root_cause_resolved, change_status, reason = self._determine_result(
            static_findings, llm_result, provider_error,
        )

        if llm_result:
            confidence_score = llm_result.confidence
            llm_reasoning = [llm_result.summary] if llm_result.summary else ["The multi-file semantic review completed."]
        else:
            confidence_score = 60 if blocking_static else 30
            llm_reasoning = [reason]
        if static_findings:
            llm_reasoning.insert(0, f"{len(static_findings)} deterministic standards finding(s) were analyzed across {len(regions)} file(s).")

        first = regions[0]
        ready = overall in {"PASS", "PASS_WITH_COMMENTS"}

        file_results: list[FileReviewResult] = []
        verdict_by_file = {
            verdict.file.strip(): verdict
            for verdict in (llm_result.file_verdicts if llm_result else [])
            if verdict.file.strip()
        }
        for region in regions:
            region_static = [
                finding for finding in static_findings
                if finding.file and str(finding.file).strip() == region.file
            ]
            region_llm = [
                finding for finding in llm_findings
                if finding.file and str(finding.file).strip() == region.file
            ]
            region_findings = self._deduplicate(region_static + region_llm)
            blocking_region = [
                finding for finding in region_findings
                if finding.severity in BLOCKING_SEVERITIES
            ]
            blocking_count = len(blocking_region)

            verdict = verdict_by_file.get(region.file.strip())
            if blocking_region:
                file_overall = "FAIL"
                file_change_status = "INCORRECT"
            elif llm_result is None:
                if provider_error.startswith("Insufficient input:"):
                    file_overall = "INSUFFICIENT_INPUT"
                else:
                    file_overall = "REVIEW_INCOMPLETE"
                file_change_status = "UNASSESSABLE"
            elif verdict:
                file_change_status = verdict.change_status
                if verdict.change_status == "INCORRECT":
                    file_overall = "FAIL"
                elif verdict.change_status in {"PARTIAL", "UNASSESSABLE"}:
                    file_overall = "PASS_WITH_COMMENTS" if verdict.change_status == "PARTIAL" else "INSUFFICIENT_INPUT"
                    if verdict.change_status == "UNASSESSABLE":
                        file_change_status = "UNASSESSABLE"
                elif region_findings:
                    file_overall = "PASS_WITH_COMMENTS"
                    file_change_status = "CORRECT"
                else:
                    file_overall = "PASS"
                    file_change_status = "CORRECT"
            elif region_findings:
                file_overall = "PASS_WITH_COMMENTS"
                file_change_status = "CORRECT"
            else:
                file_overall = "PASS"
                file_change_status = "CORRECT"

            file_results.append(FileReviewResult(
                file=self._display_review_file(region.file),
                extension=Path(region.file).suffix.lower(),
                function=region.function,
                lineStart=region.line_start,
                lineEnd=region.line_end,
                overallResult=file_overall,
                changeStatus=file_change_status,
                blockingFindings=blocking_count,
                findings=region_findings,
            ))

        if any(item.overall_result == "FAIL" for item in file_results):
            overall = "FAIL"
            change_status = "INCORRECT"
            issue_addressed = any(item.issue_addressed for item in llm_result.file_verdicts) if llm_result and llm_result.file_verdicts else issue_addressed
            root_cause_resolved = all(item.root_cause_resolved for item in llm_result.file_verdicts) if llm_result and llm_result.file_verdicts else root_cause_resolved
            reason = "Fail: at least one changed file was INCORRECT or contains a high- or critical-severity finding."
        elif any(item.overall_result == "REVIEW_INCOMPLETE" for item in file_results):
            overall = "REVIEW_INCOMPLETE"
            change_status = "UNASSESSABLE"
            reason = provider_error or "Review incomplete: the LLM did not return a usable review."
        elif any(item.overall_result == "INSUFFICIENT_INPUT" for item in file_results):
            overall = "INSUFFICIENT_INPUT"
            change_status = "UNASSESSABLE"
            reason = "Insufficient input: at least one changed file was not confidently assessable."
        elif any(item.overall_result == "PASS_WITH_COMMENTS" for item in file_results) and overall == "PASS":
            overall = "PASS_WITH_COMMENTS"
            reason = "Pass with comments: at least one changed file has comments or partial implementation."

        ready = overall in {"PASS", "PASS_WITH_COMMENTS"}
        return ReviewReport(
            ticket_id=review_input.ticket.id,
            overall_result=overall,
            confidence=Confidence(score=max(0, min(100, confidence_score)), reasoning=llm_reasoning[:4]),
            summary=llm_result.summary if llm_result and llm_result.summary else reason,
            ticket_alignment=TicketAlignment(
                issue_addressed=issue_addressed,
                root_cause_resolved=root_cause_resolved,
                acceptance_criteria_provided=False,
            ),
            changed_region=ChangedRegionResult(
                file=self._display_review_file(first.file),
                extension=Path(first.file).suffix.lower(),
                function=first.function,
                line_start=first.line_start,
                line_end=first.line_end,
                change_status=change_status,
            ),
            standards_analysis=standards_analysis,
            review_findings=llm_findings,
            llm_usage=llm_usage,
            llm_analysis=LLMAnalysis(
                provider=self.provider_name,
                model=self.provider.model if self.provider else "",
                executed=llm_result is not None,
                summary=llm_result.summary if llm_result else "",
                confidence=llm_result.confidence if llm_result else 0,
                reasoning=llm_reasoning,
                findings=llm_findings,
            ),
            llm_provider_error=provider_error,
            ready_for_merge=ready,
            final_decision_reason=reason,
            changed_regions=file_results,
        )

    def _load_profile(self, profile_name: str) -> dict:
        path = self.project_root / "standards" / f"{profile_name}.json"
        if not path.exists():
            return {"profile": profile_name, "languageRules": {}}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"profile": profile_name, "languageRules": {}}

    def _normalize_llm_findings(self, raw_findings: list[dict] | list[Finding], file_path: str, default_confidence: int = 0) -> list[Finding]:
        result: list[Finding] = []
        for item in raw_findings:
            try:
                if isinstance(item, Finding):
                    result.append(item.model_copy(update={"source": "llm"}))
                    continue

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
        static_findings: list[Finding],
        llm_result: LLMReviewResult | None,
        provider_error: str,
    ) -> tuple[str, bool, bool, str, str]:
        blocking_static = [
            finding for finding in static_findings
            if finding.severity in BLOCKING_SEVERITIES
        ]
        if blocking_static:
            finding = blocking_static[0]
            return (
                "FAIL",
                False,
                False,
                "INCORRECT",
                f"Fail: {finding.severity.lower()} deterministic finding - {finding.title}.",
            )

        if provider_error.startswith("Insufficient input:"):
            return "INSUFFICIENT_INPUT", False, False, "UNASSESSABLE", provider_error

        if llm_result is not None:
            blocking_llm = []
            for finding in llm_result.findings:
                severity = finding.severity if isinstance(finding, Finding) else finding.get("severity")
                if severity in BLOCKING_SEVERITIES:
                    blocking_llm.append(finding)
            if blocking_llm:
                finding = blocking_llm[0]
                if isinstance(finding, Finding):
                    title = str(finding.title or "High- or critical-severity finding")
                    description = str(finding.description or "The LLM identified a high- or critical-severity finding.")
                else:
                    title = str(finding.get("title") or "High- or critical-severity finding")
                    description = str(finding.get("description") or "The LLM identified a high- or critical-severity finding.")
                severity = finding.severity if isinstance(finding, Finding) else finding.get("severity")
                return (
                    "FAIL",
                    llm_result.issue_addressed,
                    llm_result.root_cause_resolved,
                    "INCORRECT",
                    f"Fail: {str(severity).lower()} LLM finding - {title}. {description}",
                )

        if llm_result is None:
            if provider_error.startswith("Insufficient input:"):
                return "INSUFFICIENT_INPUT", False, False, "UNASSESSABLE", provider_error
            return "REVIEW_INCOMPLETE", False, False, "UNASSESSABLE", "Review incomplete: the LLM did not return a result."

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

    def _normalize_review_response(self, raw: object, regions: list | None = None) -> dict:
        if not isinstance(raw, dict):
            return {}

        normalized = dict(raw)
        normalized.setdefault("issueAddressed", False)
        normalized.setdefault("rootCauseResolved", False)
        normalized.setdefault("changeStatus", "UNASSESSABLE")
        normalized.setdefault("confidence", 0)
        normalized.setdefault("summary", "")

        allowed_statuses = {"CORRECT", "INCORRECT", "PARTIAL", "UNASSESSABLE"}
        normalized["issueAddressed"] = normalized.get("issueAddressed") is True
        normalized["rootCauseResolved"] = normalized.get("rootCauseResolved") is True
        normalized["changeStatus"] = str(normalized.get("changeStatus") or "UNASSESSABLE").upper()
        if normalized["changeStatus"] not in allowed_statuses:
            normalized["changeStatus"] = "UNASSESSABLE"
        try:
            normalized["confidence"] = max(0, min(100, int(normalized.get("confidence") or 0)))
        except (TypeError, ValueError):
            normalized["confidence"] = 0

        raw_findings = normalized.get("findings")
        findings = []
        if isinstance(raw_findings, list):
            for finding in raw_findings:
                if isinstance(finding, dict):
                    findings.append(finding)
                elif isinstance(finding, str) and finding.strip():
                    findings.append({
                        "severity": "MEDIUM",
                        "category": "general",
                        "title": "LLM review finding",
                        "description": finding.strip(),
                        "recommendation": "Review the LLM summary and deterministic findings before merge.",
                    })
        normalized["findings"] = findings

        raw_verdicts = normalized.get("fileVerdicts")
        verdicts = list(raw_verdicts) if isinstance(raw_verdicts, list) else []
        normalized_verdicts = []

        if regions:
            for index, region in enumerate(regions):
                verdict = dict(verdicts[index]) if index < len(verdicts) and isinstance(verdicts[index], dict) else {}
                verdict.setdefault("file", region.file)
                verdict.setdefault("issueAddressed", False)
                verdict.setdefault("rootCauseResolved", False)
                verdict.setdefault("changeStatus", "UNASSESSABLE")
                verdict.setdefault("confidence", 0)
                verdict.setdefault("summary", "")
                verdict["issueAddressed"] = verdict.get("issueAddressed") is True
                verdict["rootCauseResolved"] = verdict.get("rootCauseResolved") is True
                verdict["changeStatus"] = str(verdict.get("changeStatus") or "UNASSESSABLE").upper()
                if verdict["changeStatus"] not in allowed_statuses:
                    verdict["changeStatus"] = "UNASSESSABLE"
                try:
                    verdict["confidence"] = max(0, min(100, int(verdict.get("confidence") or 0)))
                except (TypeError, ValueError):
                    verdict["confidence"] = 0
                normalized_verdicts.append(verdict)

        normalized["fileVerdicts"] = normalized_verdicts

        if regions:
            if normalized_verdicts:
                normalized["issueAddressed"] = all(verdict.get("issueAddressed") is True for verdict in normalized_verdicts)
                normalized["rootCauseResolved"] = all(verdict.get("rootCauseResolved") is True for verdict in normalized_verdicts)
                verdict_statuses = [str(verdict.get("changeStatus") or "UNASSESSABLE") for verdict in normalized_verdicts]
                if "INCORRECT" in verdict_statuses:
                    normalized["changeStatus"] = "INCORRECT"
                elif "UNASSESSABLE" in verdict_statuses:
                    normalized["changeStatus"] = "UNASSESSABLE"
                elif "PARTIAL" in verdict_statuses:
                    normalized["changeStatus"] = "PARTIAL"
                else:
                    normalized["changeStatus"] = "CORRECT"
                verdict_confidence = [int(verdict.get("confidence") or 0) for verdict in normalized_verdicts]
                if not normalized.get("confidence"):
                    normalized["confidence"] = round(sum(verdict_confidence) / len(verdict_confidence)) if verdict_confidence else 0
            else:
                normalized["changeStatus"] = "UNASSESSABLE"

        return normalized

    @staticmethod
    def _display_review_file(file_name: str) -> str:
        raw = str(file_name or "").strip()
        if not raw:
            return ""

        candidate = Path(raw).expanduser()
        repo_root_text = os.getenv("BASE_ROOT_DIRECTORY")
        if candidate.is_absolute() and repo_root_text:
            try:
                return candidate.resolve().relative_to(Path(repo_root_text).expanduser().resolve()).as_posix()
            except (ValueError, OSError):
                return candidate.name

        return raw.replace("\\", "/").lstrip("./")
