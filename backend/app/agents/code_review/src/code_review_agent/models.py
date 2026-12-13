from __future__ import annotations

from typing import Any, Literal
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
OverallResult = Literal["PASS", "PASS_WITH_COMMENTS", "FAIL", "REVIEW_INCOMPLETE", "INSUFFICIENT_INPUT"]


class TicketDetails(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str = Field(default="", min_length=0)
    summary: str = Field(default="")
    description: str = Field(default="")
    expected_output: str = Field(default="", validation_alias=AliasChoices("expected_output", "expectedOutput", "expected output"))
    actual_output: str = Field(default="", validation_alias=AliasChoices("actual_output", "actualOutput", "actual output"))
    affected_area: str = Field(default="", validation_alias=AliasChoices("affected_area", "affectedArea", "affected area"))
    issue_type: str | None = Field(default=None, alias="issueType")
    priority: str | None = None
    labels: list[str] = Field(default_factory=list)

    @field_validator("id", "summary", "description", "expected_output", "actual_output", "affected_area")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class RootCauseDetails(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    status: str = ""
    file: str = ""
    function: str = ""
    line_range: str = Field(default="", validation_alias=AliasChoices("line_range", "lineRange", "line range"))
    reason: str = ""
    alternative_causes: list[str] = Field(default_factory=list, validation_alias=AliasChoices("alternative_causes", "alternativeCauses"))


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    file: str = ""
    function: str = ""
    line_range: str = Field(default="", validation_alias=AliasChoices("line_range", "lineRange", "line range"))
    snippet: str = ""
    relationship: str = ""
    reason: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class ChangedRegion(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    file: str = Field(default="")
    function: str = ""
    line_start: int = Field(default=0, ge=0, alias="lineStart")
    line_end: int = Field(default=0, ge=0, alias="lineEnd")
    before_code: str = Field(default="", validation_alias=AliasChoices("before_code", "beforeCode", "Before_code", "BeforeCode"))
    after_code: str = Field(default="", validation_alias=AliasChoices("after_code", "afterCode", "Developed_code", "DevelopedCode"))
    patch: str = ""
    git_status: str = Field(default="", validation_alias=AliasChoices("git_status", "gitStatus", "status"))
    additions: int = Field(default=0, ge=0)
    deletions: int = Field(default=0, ge=0)
    binary: bool = False

    @model_validator(mode="after")
    def validate_lines(self) -> "ChangedRegion":
        if self.line_end and self.line_start > self.line_end:
            raise ValueError("lineStart cannot be greater than lineEnd")
        return self


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    ticket: TicketDetails = Field(default_factory=TicketDetails)
    changed_region: ChangedRegion = Field(default_factory=ChangedRegion, alias="changedRegion")
    changed_regions: list[ChangedRegion] = Field(default_factory=list, alias="changedRegions")
    coding_standards_profile: str = Field(default="classic-asp-team", alias="codingStandardsProfile")

    root_cause: RootCauseDetails = Field(default_factory=RootCauseDetails, validation_alias=AliasChoices("root_cause", "rootCause"))
    evidence: list[EvidenceItem] = Field(default_factory=list)
    recommended_fix_strategy: str = Field(default="", validation_alias=AliasChoices("recommended_fix_strategy", "recommendedFixStrategy"))
    minimum_safe_change: str = Field(default="", validation_alias=AliasChoices("minimum_safe_change", "minimumSafeChange"))
    alternative_fix_strategies: list[str] = Field(default_factory=list, validation_alias=AliasChoices("alternative_fix_strategies", "alternativeFixStrategies"))
    potential_risks: list[str] = Field(default_factory=list, validation_alias=AliasChoices("potential_risks", "potentialRisks"))
    verification_plan: dict[str, Any] = Field(default_factory=dict, validation_alias=AliasChoices("verification_plan", "verificationPlan"))
    impact_analysis: dict[str, Any] = Field(default_factory=dict, validation_alias=AliasChoices("impact_analysis", "impactAnalysis"))
    documentation_insights: dict[str, Any] = Field(default_factory=dict, validation_alias=AliasChoices("documentation_insights", "documentationInsights"))
    evidence_analysis: dict[str, Any] = Field(default_factory=dict, validation_alias=AliasChoices("evidence_analysis", "evidenceAnalysis"))
    remaining_fixes: list[dict[str, Any]] = Field(default_factory=list, validation_alias=AliasChoices("remaining_fixes", "remainingFixes"))
    patch_applied: bool = False

    @model_validator(mode="before")
    @classmethod
    def normalize_development_report(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data

        normalized = dict(data)

        ticket_context = normalized.get("ticket_context", normalized.get("ticketContext", {}))
        if isinstance(ticket_context, dict):
            normalized.setdefault("ticket_id", ticket_context.get("ticket_id", ticket_context.get("ticketId", "")))
            normalized.setdefault("summary", ticket_context.get("reported_problem", ticket_context.get("summary", "")))
            observations = ticket_context.get("observations", [])
            normalized.setdefault("description", "\n".join(str(v) for v in observations) if observations else ticket_context.get("description", ""))
            normalized.setdefault("expected_output", ticket_context.get("expected_output", ticket_context.get("expectedOutput", "")))
            normalized.setdefault("actual_output", ticket_context.get("actual_output", ticket_context.get("actualOutput", "")))
            normalized.setdefault("affected_area", ticket_context.get("affected_area", ticket_context.get("affectedArea", "")))

        recommended_action = normalized.get("recommended_action", normalized.get("recommendedAction", {}))
        if isinstance(recommended_action, dict):
            normalized.setdefault("recommended_fix_strategy", recommended_action.get("primary_recommendation", ""))
            normalized.setdefault("alternative_fix_strategies", recommended_action.get("alternative_actions", []))
            normalized.setdefault("potential_risks", recommended_action.get("risks", []))

        localized_defect = normalized.get("localized_defect", normalized.get("localizedDefect", {}))
        if isinstance(localized_defect, dict):
            start_line = localized_defect.get("start_line", localized_defect.get("startLine"))
            end_line = localized_defect.get("end_line", localized_defect.get("endLine"))
            defective_line = localized_defect.get("defective_line", localized_defect.get("defectiveLine"))
            line_range = f"{start_line}-{end_line}" if start_line and end_line else str(defective_line or "")
            normalized.setdefault("root_cause", {
                "status": "localized",
                "file": localized_defect.get("file", ""),
                "function": localized_defect.get("artifact_name", localized_defect.get("artifactName", "")),
                "line_range": line_range,
                "reason": localized_defect.get("explanation", ""),
                "alternative_causes": [],
            })
            normalized.setdefault("evidence", [{
                "file": localized_defect.get("file", ""),
                "function": localized_defect.get("artifact_name", localized_defect.get("artifactName", "")),
                "line_range": str(defective_line or line_range),
                "snippet": localized_defect.get("defective_code", localized_defect.get("defectiveCode", "")),
                "relationship": "DIRECT_CODE",
                "reason": localized_defect.get("explanation", ""),
                "confidence": 0.8,
            }])

        nested_ticket = normalized.get("ticket")
        if hasattr(nested_ticket, "model_dump"):
            nested_ticket = nested_ticket.model_dump(by_alias=True)
        if not isinstance(nested_ticket, dict):
            nested_ticket = {}

        ticket = dict(nested_ticket)
        ticket.setdefault("id", normalized.get("ticket_id", normalized.get("ticketId", "")))
        ticket.setdefault("summary", normalized.get("summary", ""))
        ticket.setdefault("description", normalized.get("description", ""))
        ticket.setdefault("expected_output", normalized.get("expected_output", normalized.get("expectedOutput", "")))
        ticket.setdefault("actual_output", normalized.get("actual_output", normalized.get("actualOutput", "")))
        ticket.setdefault("affected_area", normalized.get("affected_area", normalized.get("affectedArea", "")))
        normalized["ticket"] = ticket

        nested_region = normalized.get("changedRegion", normalized.get("changed_region"))
        if hasattr(nested_region, "model_dump"):
            nested_region = nested_region.model_dump(by_alias=True)
        if not isinstance(nested_region, dict):
            nested_region = {}

        region = dict(nested_region)
        root_cause = normalized.get("root_cause", normalized.get("rootCause", {}))
        if isinstance(root_cause, dict):
            region.setdefault("file", root_cause.get("file", ""))
            region.setdefault("function", root_cause.get("function", ""))

            line_range = str(root_cause.get("line_range", root_cause.get("lineRange", "")))
            if line_range:
                bounds = [part.strip() for part in line_range.replace(" ", "").split("-")]
                if len(bounds) == 2 and bounds[0].isdigit() and bounds[1].isdigit():
                    region.setdefault("lineStart", int(bounds[0]))
                    region.setdefault("lineEnd", int(bounds[1]))

        if not region.get("file"):
            evidence = normalized.get("evidence", [])
            if isinstance(evidence, list):
                for item in evidence:
                    if isinstance(item, dict) and item.get("file"):
                        region["file"] = item.get("file", "")
                        region.setdefault("function", item.get("function", ""))
                        line_range = str(item.get("line_range", item.get("lineRange", "")))
                        if line_range:
                            bounds = [part.strip() for part in line_range.replace(" ", "").split("-")]
                            if len(bounds) == 2 and bounds[0].isdigit() and bounds[1].isdigit():
                                region.setdefault("lineStart", int(bounds[0]))
                                region.setdefault("lineEnd", int(bounds[1]))
                        break

        if "before_code" not in region:
            region["before_code"] = region.pop("beforeCode", normalized.get("before_code", normalized.get("beforeCode", normalized.get("Before_code", normalized.get("BeforeCode", "")))))
        if "after_code" not in region:
            region["after_code"] = region.pop("afterCode", normalized.get("after_code", normalized.get("afterCode", normalized.get("Developed_code", normalized.get("DevelopedCode", "")))))
        normalized["changedRegion"] = region

        if isinstance(normalized.get("changedRegions"), list):
            if normalized["changedRegions"] and not region:
                normalized["changedRegion"] = normalized["changedRegions"][0]

        return normalized

    @model_validator(mode="after")
    def synchronize_changed_regions(self) -> "ReviewInput":
        if self.changed_regions:
            if not self.changed_region.file:
                self.changed_region = self.changed_regions[0]
        elif self.changed_region.file or self.changed_region.before_code or self.changed_region.after_code:
            self.changed_regions = [self.changed_region]
        return self


class Finding(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    severity: Severity
    category: Literal["security", "coding-standard", "syntax", "validation", "database", "repository-standard", "general"]
    title: str
    description: str
    file: str | None = None
    line: int | None = None
    recommendation: str | None = None
    source: Literal["static", "llm"] = "static"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class Confidence(BaseModel):
    score: int = Field(ge=0, le=100)
    reasoning: list[str] = Field(default_factory=list)


class TicketAlignment(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    issue_addressed: bool = Field(alias="issueAddressed")
    root_cause_resolved: bool = Field(alias="rootCauseResolved")
    acceptance_criteria_provided: bool = Field(default=False, alias="acceptanceCriteriaProvided")


class ChangedRegionResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    file: str
    extension: str
    function: str
    line_start: int = Field(alias="lineStart")
    line_end: int = Field(alias="lineEnd")
    change_status: str = Field(alias="changeStatus")


class FileReviewResult(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    file: str
    extension: str
    function: str
    line_start: int = Field(default=0, alias="lineStart")
    line_end: int = Field(default=0, alias="lineEnd")
    overall_result: OverallResult = Field(alias="overallResult")
    change_status: str = Field(alias="changeStatus")
    blocking_findings: int = Field(default=0, alias="blockingFindings")
    findings: list[Finding] = Field(default_factory=list)


class StandardsAnalysis(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    profile: str
    blocking_findings: int = Field(alias="blockingFindings")
    findings: list[Finding] = Field(default_factory=list)


class LLMUsage(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    provider: str = "gemini"
    model: str = ""
    prompt_tokens: int = Field(default=0, ge=0, alias="promptTokens")
    completion_tokens: int = Field(default=0, ge=0, alias="completionTokens")
    total_tokens: int = Field(default=0, ge=0, alias="totalTokens")
    usage_available: bool = Field(default=False, alias="usageAvailable")
    source: Literal["provider", "estimated", "unavailable"] = "unavailable"


class LLMAnalysis(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    provider: str = "gemini"
    model: str = ""
    executed: bool = False
    summary: str = ""
    confidence: int = Field(default=0, ge=0, le=100)
    reasoning: list[str] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)


class ReviewReport(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    ticket_id: str = Field(alias="ticketId")
    overall_result: OverallResult = Field(alias="overallResult")
    confidence: Confidence
    summary: str
    ticket_alignment: TicketAlignment = Field(alias="ticketAlignment")
    changed_region: ChangedRegionResult = Field(alias="changedRegion")
    standards_analysis: StandardsAnalysis = Field(alias="standardsAnalysis")
    review_findings: list[Finding] = Field(default_factory=list, alias="reviewFindings")
    llm_usage: LLMUsage = Field(alias="llmUsage")
    llm_provider_error: str = Field(default="", alias="llmProviderError")
    llm_analysis: LLMAnalysis = Field(default_factory=LLMAnalysis, alias="llmAnalysis")
    ready_for_merge: bool = Field(alias="readyForMerge")
    final_decision_reason: str = Field(alias="finalDecisionReason")
    changed_regions: list[FileReviewResult] = Field(default_factory=list, alias="changedRegions")


class LLMFileVerdict(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    file: str
    issue_addressed: bool = Field(alias="issueAddressed")
    root_cause_resolved: bool = Field(alias="rootCauseResolved")
    change_status: Literal["CORRECT", "INCORRECT", "PARTIAL", "UNASSESSABLE"] = Field(alias="changeStatus")
    confidence: int = Field(default=0, ge=0, le=100)
    summary: str = ""


class LLMReviewResult(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    issue_addressed: bool = Field(alias="issueAddressed")
    root_cause_resolved: bool = Field(alias="rootCauseResolved")
    change_status: Literal["CORRECT", "INCORRECT", "PARTIAL", "UNASSESSABLE"] = Field(alias="changeStatus")
    confidence: int = Field(ge=0, le=100)
    summary: str = ""
    findings: list[Finding] = Field(default_factory=list)
    file_verdicts: list[LLMFileVerdict] = Field(default_factory=list, alias="fileVerdicts")
