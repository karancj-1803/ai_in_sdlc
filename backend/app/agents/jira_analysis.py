import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

from app.graph.state import AgentState
from app.agents.llm_retry import call_with_retry, is_transient_llm_error
from app.utils import log_agent_file, log_agent_terminal


_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_PROJECT_ROOT = _BACKEND_ROOT.parent
load_dotenv(_BACKEND_ROOT / ".env")
load_dotenv(_PROJECT_ROOT / ".env")


def _is_rag_enabled() -> bool:
    value = (os.getenv("RAG") or "0").strip().lower()
    return value in {"1", "true", "yes", "on"}


def _get_llm_provider() -> str:
    return (
        (os.getenv("API_PROVIDER") or os.getenv("LLM_PROVIDER") or "google")
        .strip()
        .lower()
    )


def _get_api_key(provider: str) -> Optional[str]:
    provider_aliases = {
        "openai": ["OPENAI_API_KEY", "API_KEY"],
        "azure": ["AZURE_OPENAI_API_KEY", "API_KEY"],
        "google": ["GOOGLE_API_KEY", "API_KEY"],
        "anthropic": ["ANTHROPIC_API_KEY", "API_KEY"],
        "groq": ["GROQ_API_KEY", "API_KEY"],
    }
    for env_name in provider_aliases.get(provider, ["API_KEY"]):
        value = os.getenv(env_name)
        if value and value.strip():
            return value.strip()
    return None


def _get_required_env_names(provider: str) -> list[str]:
    provider_aliases = {
        "openai": ["OPENAI_API_KEY", "API_KEY"],
        "azure": ["AZURE_OPENAI_API_KEY", "API_KEY"],
        "google": ["GOOGLE_API_KEY", "API_KEY"],
        "anthropic": ["ANTHROPIC_API_KEY", "API_KEY"],
        "groq": ["GROQ_API_KEY", "API_KEY"],
    }
    return provider_aliases.get(provider, ["API_KEY"])


def _validate_llm_configuration() -> str:
    provider = _get_llm_provider()
    env_names = _get_required_env_names(provider)
    api_key = _get_api_key(provider)

    if not api_key:
        raise ValueError(
            f"Missing LLM API key for provider '{provider}'. Set one of: {', '.join(env_names)}."
        )

    if provider == "azure":
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
        deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
        if not endpoint or not deployment:
            raise ValueError(
                "Azure provider is selected but AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT are not configured."
            )

    return provider


def _build_langchain_model(model_override: Optional[str] = None) -> Optional[Any]:
    provider = _get_llm_provider()
    api_key = _get_api_key(provider)

    if not api_key:
        return None

    try:
        if provider == "openai":
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.2")),
                api_key=api_key,
            )

        if provider == "azure":
            from langchain_openai import AzureChatOpenAI

            endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
            deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT")
            if not endpoint or not deployment:
                return None
            return AzureChatOpenAI(
                azure_deployment=deployment,
                azure_endpoint=endpoint,
                api_key=api_key,
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.2")),
            )

        if provider in {"google", "gemini"}:
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=model_override or os.getenv("GOOGLE_MODEL", "gemini-1.5-flash"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.2")),
                google_api_key=api_key,
                max_retries=1,  # waiting and backup-model switching are done by call_with_retry
            )

        if provider == "anthropic":
            from langchain_anthropic import ChatAnthropic

            return ChatAnthropic(
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-haiku-20240307"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.2")),
                api_key=api_key,
            )

        if provider == "groq":
            from langchain_groq import ChatGroq

            return ChatGroq(
                model=os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                temperature=float(os.getenv("OPENAI_TEMPERATURE", "0.2")),
                api_key=api_key,
            )
    except Exception:
        return None

    return None


class IssueSummary(BaseModel):
    reported_problem: str
    affected_area: str = ""
    business_impact: str = ""
    actual_output: str = ""
    expected_output: str = ""


class EvidenceAnalysis(BaseModel):
    symptoms: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)


class DocumentationInsights(BaseModel):
    relevant_documents: list[str] = Field(default_factory=list)
    relevant_pages: list[str] = Field(default_factory=list)
    relevant_sections: list[str] = Field(default_factory=list)
    key_findings: list[str] = Field(default_factory=list)


class ConfidenceAssessment(BaseModel):
    confidence_level: str = "medium"
    explanation: str = ""


class RootCauseAnalysis(BaseModel):
    likely_root_cause: str = ""
    supporting_evidence: list[str] = Field(default_factory=list)
    alternative_hypotheses: list[str] = Field(default_factory=list)
    confidence: ConfidenceAssessment = Field(default_factory=ConfidenceAssessment)


class RecommendedAction(BaseModel):
    primary_recommendation: str = ""
    alternative_actions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class VerificationPlan(BaseModel):
    validation_steps: list[str] = Field(default_factory=list)
    expected_results: list[str] = Field(default_factory=list)
    regression_checks: list[str] = Field(default_factory=list)


class JiraDecision(BaseModel):
    issue_scope: str = "application"
    route: str = "code_analysis"
    decision_reason: str = ""


class JiraAnalysisOutput(BaseModel):
    issue_summary: IssueSummary
    evidence_analysis: EvidenceAnalysis
    documentation_insights: DocumentationInsights
    root_cause_analysis: RootCauseAnalysis
    recommended_action: RecommendedAction
    verification_plan: VerificationPlan
    jira_decision: JiraDecision


def extract_llm_usage(response: Any) -> Dict[str, Any]:
    usage: Dict[str, Any] = {
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "prompt_tokens": None,
        "completion_tokens": None,
        "model": None,
        "provider": _get_llm_provider(),
    }

    def as_int(value: Any) -> Any:
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            try:
                return int(stripped)
            except ValueError:
                return None
        return None

    def assign_value(target: Dict[str, Any], key: str, value: Any) -> None:
        if key in target and target[key] is None and value is not None:
            target[key] = value

    def extract_from_mapping(mapping: Any) -> None:
        if mapping is None:
            return

        if isinstance(mapping, dict):
            assign_value(usage, "input_tokens", as_int(mapping.get("input_tokens")))
            assign_value(usage, "input_tokens", as_int(mapping.get("prompt_tokens")))
            assign_value(
                usage, "input_tokens", as_int(mapping.get("prompt_token_count"))
            )
            assign_value(usage, "output_tokens", as_int(mapping.get("output_tokens")))
            assign_value(
                usage, "output_tokens", as_int(mapping.get("completion_tokens"))
            )
            assign_value(
                usage, "output_tokens", as_int(mapping.get("candidates_token_count"))
            )
            assign_value(usage, "total_tokens", as_int(mapping.get("total_tokens")))
            assign_value(
                usage, "total_tokens", as_int(mapping.get("total_token_count"))
            )
            assign_value(
                usage, "model", mapping.get("model_name") or mapping.get("model")
            )

            nested_usage = (
                mapping.get("usage_metadata")
                or mapping.get("token_usage")
                or mapping.get("usage")
            )
            if nested_usage is not None:
                extract_from_mapping(nested_usage)

            nested_response = mapping.get("response_metadata")
            if nested_response is not None:
                extract_from_mapping(nested_response)

            nested_additional = mapping.get("additional_kwargs")
            if nested_additional is not None:
                extract_from_mapping(nested_additional)

        for attr_name in (
            "input_tokens",
            "prompt_tokens",
            "prompt_token_count",
            "output_tokens",
            "completion_tokens",
            "candidates_token_count",
            "total_tokens",
            "total_token_count",
            "model",
            "model_name",
        ):
            value = getattr(mapping, attr_name, None)
            if value is not None:
                if attr_name in {"input_tokens", "prompt_tokens", "prompt_token_count"}:
                    assign_value(usage, "input_tokens", as_int(value))
                elif attr_name in {
                    "output_tokens",
                    "completion_tokens",
                    "candidates_token_count",
                }:
                    assign_value(usage, "output_tokens", as_int(value))
                elif attr_name in {"total_tokens", "total_token_count"}:
                    assign_value(usage, "total_tokens", as_int(value))
                elif attr_name in {"model", "model_name"}:
                    assign_value(usage, "model", value)

    candidates = [
        response,
        getattr(response, "usage_metadata", None),
        getattr(response, "response_metadata", None),
        getattr(response, "additional_kwargs", None),
        getattr(response, "metadata", None),
    ]
    for candidate in candidates:
        extract_from_mapping(candidate)

    if usage["input_tokens"] is None and usage["prompt_tokens"] is not None:
        usage["input_tokens"] = usage["prompt_tokens"]
    if usage["output_tokens"] is None and usage["completion_tokens"] is not None:
        usage["output_tokens"] = usage["completion_tokens"]

    usage["prompt_tokens"] = usage["input_tokens"]
    usage["completion_tokens"] = usage["output_tokens"]

    for key in list(usage.keys()):
        value = usage.get(key)
        if isinstance(value, str) and value.strip() == "":
            usage[key] = None

    return usage


def retrieve_help_context(summary: str, description: str, limit: int = 5) -> list[dict]:
    """Retrieve help content only when RAG is enabled."""
    if not _is_rag_enabled():
        return []

    retriever = None
    try:
        from app.help_portal.retriever import HelpPortalRetriever

        retriever = HelpPortalRetriever()
        return retriever.search(
            query=f"Summary: {summary}\nDescription: {description}",
            limit=limit,
        )
    except Exception as exc:
        log_agent_terminal(
            "jira_analysis",
            "warning",
            None,
            error=f"RAG retrieval failed: {exc}",
        )
        return []
    finally:
        if retriever is not None:
            close = getattr(retriever, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass


def _normalize_documentation_insights(
    documentation_insights: Dict[str, Any],
    retrieved_context: list[dict],
) -> Dict[str, Any]:
    if not isinstance(documentation_insights, dict):
        documentation_insights = {}

    relevant_documents = documentation_insights.get("relevant_documents")
    if not isinstance(relevant_documents, list):
        relevant_documents = []

    relevant_pages = documentation_insights.get("relevant_pages")
    if not isinstance(relevant_pages, list):
        relevant_pages = []

    for doc in retrieved_context or []:
        title = str(
            doc.get("title") or doc.get("page_name") or doc.get("pageName") or ""
        ).strip()
        if title and title not in relevant_pages:
            relevant_pages.append(title)
        if title and title not in relevant_documents:
            relevant_documents.append(title)

    if not relevant_pages and relevant_documents:
        relevant_pages = relevant_documents.copy()

    documentation_insights["relevant_documents"] = relevant_documents
    documentation_insights["relevant_pages"] = relevant_pages
    documentation_insights.setdefault("relevant_sections", [])
    documentation_insights.setdefault("key_findings", [])

    for key in (
        "relevant_documents",
        "relevant_pages",
        "relevant_sections",
        "key_findings",
    ):
        values = documentation_insights.get(key)
        if not isinstance(values, list):
            documentation_insights[key] = []
        else:
            documentation_insights[key] = [
                str(value).strip() for value in values if str(value).strip()
            ]

    return documentation_insights


def _normalize_analysis_payload(
    payload: Dict[str, Any],
    retrieved_context: Optional[list[dict]] = None,
) -> Dict[str, Any]:

    normalized = payload.copy()

    for key in (
        "issue_summary",
        "evidence_analysis",
        "documentation_insights",
        "root_cause_analysis",
        "recommended_action",
        "verification_plan",
        "jira_decision",
    ):
        value = normalized.get(key)
        if not isinstance(value, dict):
            normalized[key] = {}

    issue_summary = normalized.get("issue_summary") or {}
    if not isinstance(issue_summary, dict):
        issue_summary = {}
    if not issue_summary.get("actual_output"):
        issue_summary["actual_output"] = ""
    if not issue_summary.get("expected_output"):
        issue_summary["expected_output"] = ""
    normalized["issue_summary"] = issue_summary

    root_cause = normalized.get("root_cause_analysis") or {}
    if not isinstance(root_cause, dict):
        root_cause = {}
    if not isinstance(root_cause.get("confidence"), dict):
        root_cause["confidence"] = {"confidence_level": "medium", "explanation": ""}
    normalized["root_cause_analysis"] = root_cause

    documentation_insights = normalized.get("documentation_insights") or {}
    normalized["documentation_insights"] = _normalize_documentation_insights(
        documentation_insights,
        retrieved_context or [],
    )

    return normalized


def _invoke_llm_analysis(
    raw_data: Dict[str, Any], retrieved_context: list[dict]
) -> Optional[Dict[str, Any]]:
    """Ask the model for the analysis; a busy provider is retried, then the backup model is used."""
    return call_with_retry(
        lambda model: _invoke_llm_analysis_once(raw_data, retrieved_context, model),
        "Jira Analysis Agent",
    )


def _invoke_llm_analysis_once(
    raw_data: Dict[str, Any], retrieved_context: list[dict], model_override: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    llm = _build_langchain_model(model_override)
    if llm is None:
        return None

    try:
        from langchain_core.prompts import ChatPromptTemplate

        ticket_payload = {
            "Summary": raw_data.get("Summary")
            or raw_data.get("summary")
            or "No ticket summary was provided.",
            "Description": raw_data.get("Description")
            or raw_data.get("description")
            or "No ticket description was provided.",
        }

        documentation_context = []
        for document in retrieved_context or []:
            if not isinstance(document, dict):
                continue
            documentation_context.append(
                {
                    "title": document.get("title")
                    or document.get("page_name")
                    or document.get("pageName")
                    or "",
                    "url": document.get("source_url") or document.get("url") or "",
                    "content": document.get("content") or "",
                }
            )

        if documentation_context:
            ticket_payload["Documentation context"] = documentation_context

        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    """
You are a senior backend engineer, support engineer, and Jira issue analyst.

Base all conclusions only on the information provided.

Do not invent system behavior, expected behavior, or root causes that are not supported by evidence.

If information is missing, explicitly mention it in the missing_information section.

Decide whether the issue is an external dependency/operational issue or an application product issue.
Do not rely on keyword matching alone; use the actual ticket context and evidence.

Return ONLY valid JSON.
No markdown fences.
No explanation.
No commentary.

Output must match this exact schema:

{{
  "issue_summary": {{
    "reported_problem": "string",
    "affected_area": "string",
    "business_impact": "string",
    "actual_output": "string",
    "expected_output": "string"
  }},
  "evidence_analysis": {{
    "symptoms": ["string"],
    "errors": ["string"],
    "observations": ["string"],
    "missing_information": ["string"]
  }},
  "documentation_insights": {{
    "relevant_documents": ["string"],
    "relevant_pages": ["string"],
    "relevant_sections": ["string"],
    "key_findings": ["string"]
  }},
  "root_cause_analysis": {{
    "likely_root_cause": "string",
    "supporting_evidence": ["string"],
    "alternative_hypotheses": ["string"],
    "confidence": {{
      "confidence_level": "high|medium|low",
      "explanation": "string"
    }}
  }},
  "recommended_action": {{
    "primary_recommendation": "string",
    "alternative_actions": ["string"],
    "risks": ["string"]
  }},
  "verification_plan": {{
    "validation_steps": ["string"],
    "expected_results": ["string"],
    "regression_checks": ["string"]
  }},
  "jira_decision" : {{"issue_scope": "external|application",
  "route": "jira_closure|code_analysis",
  "decision_reason": "string"}}
}}

Decision rules:
- If the issue is caused by an external provider, vendor, token, auth dependency, or service outage, set issue_scope to "external" and route to "jira_closure".
- Otherwise set issue_scope to "application" and route to "code_analysis".
- The route must be based on the actual issue analysis, not on a simple keyword match.

Confidence Rules:

High:
- Strong evidence and clear error patterns.
- Documentation directly supports the conclusion.

Medium:
- Evidence is suggestive but incomplete.

Low:
- Multiple competing explanations exist or significant details are missing.

Ensure all required fields are present.
Ensure arrays contain only strings.
            """,
                ),
                (
                    "human",
                    ("""
Analyze the following Jira issue and produce the JSON object only.

Ticket data:
{ticket_data}
            """),
                ),
            ]
        )
        structured_llm = getattr(llm, "with_structured_output", None)
        try:
            structured_model = structured_llm(JiraAnalysisOutput, include_raw=True)
            result = (prompt | structured_model).invoke({"ticket_data": ticket_payload})

            raw_response = result.get("raw") if isinstance(result, dict) else None
            usage = extract_llm_usage(raw_response or result)

            parsed_result = result.get("parsed") if isinstance(result, dict) else result
            if isinstance(parsed_result, JiraAnalysisOutput):
                payload = parsed_result.model_dump()
                payload = _normalize_analysis_payload(payload, retrieved_context)
                payload['ticket_id'] = raw_data.get("Ticket Id")
                payload["llm_usage"] = usage
                return payload
            if isinstance(parsed_result, dict):
                result_model = JiraAnalysisOutput.model_validate(parsed_result)
                payload = result_model.model_dump()
                payload = _normalize_analysis_payload(payload, retrieved_context)
                payload['ticket_id'] = raw_data.get("Ticket Id")
                payload["llm_usage"] = usage
                return payload
        except Exception as exc:
            if is_transient_llm_error(exc):
                raise  # busy provider: let call_with_retry wait instead of asking again at once
            pass

        response = llm.invoke(prompt.format_messages(ticket_data=ticket_payload))
        usage = extract_llm_usage(response)
        content = getattr(response, "content", str(response))
        if not isinstance(content, str):
            return {"llm_usage": usage}
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].lstrip()
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            return {"llm_usage": usage}
        validated = JiraAnalysisOutput.model_validate(parsed)
        payload = validated.model_dump()
        payload = _normalize_analysis_payload(payload, retrieved_context)
        payload['ticket_id'] = raw_data.get("Ticket Id")
        payload["llm_usage"] = usage
        return payload
    except Exception as exc:
        if is_transient_llm_error(exc):
            raise
        return None


def _infer_issue_scope(
    jira_raw_data: Dict[str, Any], analysis_report: Dict[str, Any]
) -> tuple[str, str, str]:
    summary_text = " ".join(
        str(value)
        for value in [
            jira_raw_data.get("Summary") or jira_raw_data.get("summary"),
            jira_raw_data.get("Description") or jira_raw_data.get("description"),
            (analysis_report.get("issue_summary") or {}).get("reported_problem"),
            (analysis_report.get("root_cause_analysis") or {}).get("likely_root_cause"),
            (analysis_report.get("recommended_action") or {}).get(
                "primary_recommendation"
            ),
        ]
        if value is not None
    ).lower()
    issue_type = str(
        jira_raw_data.get("Type") or jira_raw_data.get("type") or ""
    ).lower()
    external_markers = (
        "external",
        "vendor",
        "third-party",
        "token",
        "credential",
        "sso",
        "oauth",
        "auth provider",
        "service outage",
        "network issue",
        "incident",
        "partner",
    )
    if issue_type in {"incident", "external", "support", "request"} or any(
        marker in summary_text for marker in external_markers
    ):
        return (
            "external",
            "The ticket points to an external dependency or operational issue rather than a product code change.",
            "jira_closure",
        )
    return (
        "application",
        "The ticket is treated as an application issue and will continue through the app-change workflow.",
        "code_analysis",
    )


def run_jira_analysis(state: AgentState) -> Dict[str, Any]:
    timestamp = datetime.datetime.now().strftime("%H:%M:%S")
    jira_raw_data = state.get("jira_raw_data") or {}
    ticket_id = state.get(
        "ticket_id",
        jira_raw_data.get("Ticket Id", jira_raw_data.get("ticket_id", "UNKNOWN")),
    )

    try:
        provider = _validate_llm_configuration()
        summary = (
            jira_raw_data.get("Summary")
            or jira_raw_data.get("summary")
            or "No ticket summary was provided."
        )
        description = (
            jira_raw_data.get("Description")
            or jira_raw_data.get("description")
            or "No ticket description was provided."
        )

        rag_enabled = _is_rag_enabled()
        if rag_enabled:
            retrieved_context = retrieve_help_context(summary, description, limit=5)
            rag_status = "RAG retrieval enabled."
        else:
            retrieved_context = []
            rag_status = "RAG retrieval disabled by configuration (RAG=0)."

        urls = []
        for document in retrieved_context:
            url = document.get("source_url") or document.get("url")
            if url and url not in urls:
                urls.append(str(url).strip())

        urls = [url for url in urls if url]

        new_logs = [
            f"[{timestamp}] [Jira Analysis Agent] Starting analysis for ticket '{ticket_id}'.",
            f"[{timestamp}] [Jira Analysis Agent] Summary: {summary}",
            f"[{timestamp}] [Jira Analysis Agent] LLM provider configured: {provider}.",
            f"[{timestamp}] [Jira Analysis Agent] {rag_status}",
            f"[{timestamp}] [Jira Analysis Agent] Raw Jira payload keys: {', '.join(sorted(jira_raw_data.keys())) if isinstance(jira_raw_data, dict) and jira_raw_data else 'none'}.",
        ]

        raw_llm_analysis = _invoke_llm_analysis(jira_raw_data, retrieved_context)
        if not isinstance(raw_llm_analysis, dict):
            raise ValueError(
                f"LLM did not return a valid Jira analysis object for provider '{provider}'. "
                "Check your API key, model config, and model compatibility."
            )

        log_agent_file(
            "jira_analysis",
            "llm_analysis",
            ticket_id,
            input_data={"jira_raw_data": jira_raw_data},
            output_data={"raw_llm_analysis": raw_llm_analysis},
        )
        llm_analysis = _normalize_analysis_payload(raw_llm_analysis, retrieved_context)
        new_logs.append(
            f"[{timestamp}] [Jira Analysis Agent] LLM analysis returned successfully for ticket '{ticket_id}'. "
        )

        llm_usage = llm_analysis.pop("llm_usage", {})
        if isinstance(llm_usage, dict):
            llm_usage = extract_llm_usage(llm_usage)

        jira_decision = raw_llm_analysis.get("jira_decision")
        if not isinstance(jira_decision, dict):
            jira_decision = {}

        raw_issue_scope = str(jira_decision.get("issue_scope") or "").strip().lower()
        raw_route = str(jira_decision.get("route") or "").strip().lower()
        raw_decision_reason = str(jira_decision.get("decision_reason") or "").strip()

        issue_summary = llm_analysis.get("issue_summary") or {}
        evidence_analysis = llm_analysis.get("evidence_analysis") or {}
        root_cause_analysis = llm_analysis.get("root_cause_analysis") or {}
        recommended_action = llm_analysis.get("recommended_action") or {}
        verification_plan = llm_analysis.get("verification_plan") or {}
        jira_decision = llm_analysis.get("jira_decision") or {}

        analysis_report = {
            "ticket_id": llm_analysis.get("ticket_id") or ticket_id,
            "issue_summary": issue_summary,
            "evidence_analysis": evidence_analysis,
            "documentation_insights": llm_analysis.get("documentation_insights") or {},
            "root_cause_analysis": root_cause_analysis,
            "recommended_action": recommended_action,
            "verification_plan": verification_plan,
            "jira_decision": {
                "issue_scope": jira_decision.get("issue_scope") or "application",
                "route": jira_decision.get("route") or "code_analysis",
                "decision_reason": jira_decision.get("decision_reason") or "",
            },
            "llm_usage": llm_usage,
            "urls": urls,
        }

        llm_issue_scope = raw_issue_scope
        llm_route = raw_route
        llm_decision_reason = raw_decision_reason

        if llm_issue_scope in {"external", "application"}:
            issue_scope = llm_issue_scope
            if llm_route in {"jira_closure", "code_analysis"}:
                route = llm_route
            else:
                route = "jira_closure" if issue_scope == "external" else "code_analysis"
            decision_reason = llm_decision_reason or (
                "The issue was classified by the LLM as an external dependency issue."
                if issue_scope == "external"
                else "The issue was classified by the LLM as an application issue."
            )
        else:
            issue_scope, decision_reason, route = _infer_issue_scope(
                jira_raw_data, analysis_report
            )

        new_logs.append(
            f"[{timestamp}] [Jira Analysis Agent] Final analysis report created: issue_scope={issue_scope}, route={route}"
        )
        log_agent_file(
            "jira_analysis",
            "final_result",
            ticket_id,
            output_data={
                "analysis_report": analysis_report,
                "issue_scope": issue_scope,
                "route": route,
                "decision_reason": decision_reason,
            },
        )

        return {
            "analysis_report": analysis_report,
            "issue_scope": issue_scope,
            "route": route,
            "decision_reason": decision_reason,
            "logs": new_logs,
            "current_step": "jira_analysis",
            "completed_steps": ["jira_analysis"],
            "step_outputs": {"jira_analysis": analysis_report},
            "pending_approval": "jira_analysis",
            "approval_next": route,
            "error": None,
        }

    except Exception as exc:
        error_message = f"Jira analysis failed: {exc}"
        new_logs = [
            f"[{timestamp}] [Jira Analysis Agent] Starting analysis for ticket '{ticket_id}'.",
            f"[{timestamp}] [Jira Analysis Agent] Summary: {summary if 'summary' in locals() else 'No ticket summary was provided.'}",
            f"[{timestamp}] [Jira Analysis Agent] Error: {error_message}",
        ]
        log_agent_terminal("jira_analysis", "error", ticket_id, error=error_message)
        log_agent_file("jira_analysis", "error", ticket_id, error=error_message)
        print(error_message)
        print(new_logs)
        return {
            "analysis_report": None,
            "issue_scope": "application",
            "route": "code_analysis",
            "decision_reason": "The Jira analysis failed to classify the ticket as external; defaulting to the application workflow.",
            "logs": new_logs,
            "current_step": "jira_analysis",
            "completed_steps": [],
            "step_outputs": {"jira_analysis": None},
            "pending_approval": "jira_analysis",
            "approval_next": "code_analysis",
            "error": error_message,
        }
