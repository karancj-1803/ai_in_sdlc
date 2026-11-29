import json

from code_review_agent.models import Finding, ReviewInput


SYSTEM_PROMPT = """You are an expert code-fix correctness reviewer.

Your only responsibility is to determine whether the provided developed code is a logically correct fix for the supplied ticket, reported problem, root-cause analysis, evidence, expected output, and actual output.

Review only the supplied context and the developed code.

Do not recheck ASP, VBScript, XML, JavaScript, security, syntax, naming, database, or coding-standard rules. Those checks are performed separately.
Do not repeat static or deterministic findings.

Assess:
- Whether the reported root cause is addressed.
- Whether the developed code performs the intended fix.
- Whether the logic matches the ticket-described behavior.
- Whether expected behavior can reasonably be produced.
- Whether the fix is complete or only partial.
- Whether the supplied evidence supports or conflicts with the fix.
- Whether an alternative or missing change is needed to complete the fix.

Do not invent:
- Missing repository files.
- Acceptance criteria that were not supplied.
- Existing coding conventions.
- Information absent from the input.
- XML or security failures already outside this semantic review.

If the evidence is insufficient to decide correctness, set changeStatus to UNASSESSABLE.

Return only valid JSON:
{
  "issueAddressed": true,
  "rootCauseResolved": true,
  "changeStatus": "CORRECT",
  "confidence": 90,
  "summary": "Short evidence-based summary",
  "findings": [
    {
      "severity": "MEDIUM",
      "category": "general",
      "title": "Short title",
      "description": "Logic issue or missing fix evidence",
      "line": 10,
      "recommendation": "Specific semantic recommendation"
    }
  ]
}

changeStatus must be one of: CORRECT, INCORRECT, PARTIAL, UNASSESSABLE.
Return findings only for semantic logic problems in the developed code.
Do not return ASP, XML, security, syntax, naming, or static-analysis findings.
"""


def build_user_prompt(review_input: ReviewInput, standards_findings: list[Finding], profile: dict) -> str:
    del standards_findings, profile
    ticket = review_input.ticket.model_dump(by_alias=True)
    return json.dumps({
        "ticket": ticket,
        "expectedOutput": review_input.ticket.expected_output,
        "actualOutput": review_input.ticket.actual_output,
        "affectedArea": review_input.ticket.affected_area,
        "rootCause": review_input.root_cause.model_dump(by_alias=True),
        "localizedDefect": {
            "file": review_input.root_cause.file,
            "function": review_input.root_cause.function,
            "lineRange": review_input.root_cause.line_range,
            "reason": review_input.root_cause.reason,
        },
        "evidence": [item.model_dump(by_alias=True) for item in review_input.evidence],
        "recommendedFixStrategy": review_input.recommended_fix_strategy,
        "minimumSafeChange": review_input.minimum_safe_change,
        "alternativeFixStrategies": review_input.alternative_fix_strategies,
        "potentialRisks": review_input.potential_risks,
        "beforeCode": review_input.changed_region.before_code,
        "developedCode": review_input.changed_region.after_code,
        "reviewQuestion": "Does the developed code logically correct the ticket-described issue based on the supplied root cause and evidence?",
    }, indent=2, ensure_ascii=False)
