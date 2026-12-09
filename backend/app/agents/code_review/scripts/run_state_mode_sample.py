from __future__ import annotations

import json
import sys
from pathlib import Path


WORKSPACE_ROOT = Path(__file__).resolve().parents[5]
BACKEND_ROOT = WORKSPACE_ROOT / "backend"
PACKAGE_SRC = Path(__file__).resolve().parents[1] / "src"

sys.path.insert(0, str(BACKEND_ROOT))
sys.path.insert(0, str(PACKAGE_SRC))

from app.agents.code_review import run_code_review
from code_review_agent.models import ReviewInput
from code_review_agent.state_input import build_state_review_payload


SAMPLE_STATE = {
    "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
    "jira_raw_data": {
        "Ticket Id": "SLAC-BIG-NUMBER-CONVERSION",
        "Project": "Jira Agent",
        "Summary": "Large SLAC values cause a numeric conversion overflow",
        "Description": "The HAWB SLAC accumulation block incorrectly converts the SLAC string using CInt.",
        "Status": "In Progress",
        "Type": "functional",
        "Priority": "High",
        "Due Date": "2026-12-31",
        "Attachment": [],
        "Comments": [
            {"author": "QA", "body": "Large SLAC values fail during house total processing."}
        ],
    },
    "analysis_report": {
        "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
        "issue_summary": {
            "reported_problem": "Large SLAC values cause a numeric conversion overflow",
            "affected_area": "list_com.inc",
            "business_impact": "House AWB SLAC total processing stops or returns an error",
            "actual_output": "CInt raises a conversion or overflow error",
            "expected_output": "SLAC values should be accumulated correctly even when they exceed the CInt range",
        },
        "evidence_analysis": {
            "symptoms": ["SLAC total conversion fails", "Numeric overflow occurs"],
            "errors": ["CInt conversion overflow"],
            "observations": ["CInt is a 16-bit integer conversion", "The accumulated value is stored in strTotalSLAC"],
            "missing_information": [],
        },
        "documentation_insights": {
            "relevant_documents": ["HAWB SLAC totals implementation"],
            "relevant_pages": ["FIS135 - HAWB SLAC totals"],
            "relevant_sections": ["House AWB information"],
            "key_findings": ["SLAC value is first read as a string", "CInt is used before accumulation"],
        },
        "root_cause_analysis": {
            "likely_root_cause": "CInt is unsuitable for the expected SLAC value range",
            "supporting_evidence": ["CInt conversion occurs before accumulation"],
            "alternative_hypotheses": ["Incorrect source string formatting"],
            "confidence": {"confidence_level": "high", "explanation": "Direct source evidence supports the overflow hypothesis"},
        },
        "recommended_action": {
            "primary_recommendation": "Replace CInt(sSlac) with CLng(sSlac)",
            "alternative_actions": ["Validate the numeric string before conversion"],
            "risks": ["CLng can still overflow if the value exceeds the VBScript Long range"],
        },
        "verification_plan": {
            "validation_steps": ["Process an SLAC value exceeding CInt range", "Verify the accumulated total"],
            "expected_results": ["No overflow error", "The house total is correct"],
            "regression_checks": ["Verify normal small SLAC values", "Verify the existing IF block"],
        },
        "jira_decision": {
            "issue_scope": "application",
            "route": "code_analysis",
            "decision_reason": "The defect is in application numeric conversion logic",
        },
    },
    "code_analysis_report": {
        "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
        "repo_root": r"C:\Users\2000207829\Downloads\jira-agent-main\jira-agent-main\backend\app\test_file",
        "code_change_required": True,
        "problem_summary": "Large SLAC values cause a numeric conversion overflow",
        "investigation_status": "confirmed",
        "likely_files": [
            {
                "file": "list_com.inc",
                "line_range": "4314-4316",
                "score": 1.0,
                "reason": "The SLAC accumulation block uses CInt on sSlac",
            }
        ],
        "root_cause": {
            "status": "confirmed",
            "file": "list_com.inc",
            "function": "UpdateSLAC",
            "line_range": "4314-4316",
            "reason": "CInt is unsuitable for the expected SLAC value range",
            "alternative_causes": ["Incorrect source string formatting"],
        },
        "evidence": [
            {
                "file": "list_com.inc",
                "function": "UpdateSLAC",
                "line_range": "4314-4316",
                "snippet": "strTotalSLAC = strTotalSLAC + CInt(sSlac)",
                "relationship": "DIRECT_CODE",
                "reason": "The SLAC string is converted with CInt before accumulation",
                "confidence": 0.99,
            }
        ],
        "impact_analysis": {
            "impact_level": "high",
            "affected_screens": ["HAWB / House AWB information"],
            "affected_files": ["list_com.inc"],
            "affected_functions": ["UpdateSLAC"],
            "affected_includes": ["list_com.inc"],
            "affected_javascript_files": [],
        },
        "recommended_fix_strategy": "Replace CInt(sSlac) with CLng(sSlac)",
        "minimum_safe_change": "Change only the CInt conversion while preserving the existing IF block",
        "alternative_fix_strategies": ["Validate the numeric string before conversion"],
        "potential_risks": ["CLng may overflow outside the VBScript Long range"],
        "single_problem_file": {
            "file": "list_com.inc",
            "line_range": "4314-4316",
            "function": "UpdateSLAC",
            "snippet": "strTotalSLAC = strTotalSLAC + CInt(sSlac)",
            "code_fix_suggestion": "Replace CInt(sSlac) with CLng(sSlac)",
        },
        "needs_code_change": True,
        "validation_steps": ["Add a large SLAC value", "Verify the accumulated total"],
        "notes": ["Evidence strength: direct source evidence"],
    },
    "code_patch": {
        "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
        "patched_files": [
            {
                "file_path": "list_com.inc",
                "diff": "- strTotalSLAC = strTotalSLAC + CInt(sSlac)\n+ strTotalSLAC = strTotalSLAC + CLng(sSlac)",
            }
        ],
        "summary": "Replace CInt with CLng for SLAC accumulation",
        "risk": "Low",
        "status": "WAITING_APPROVAL",
        "patch": {
            "summary": "Replace CInt with CLng",
            "risk": "Low",
            "changes": [
                {
                    "operation": "replace",
                    "old_code": "strTotalSLAC = strTotalSLAC + CInt(sSlac)",
                    "new_code": "strTotalSLAC = strTotalSLAC + CLng(sSlac)",
                }
            ],
        },
        "patch_applied": True,
        "validation": {"match_count": 1, "structural_warnings": []},
    },
    "needs_code_change": True,
    "code_review_input_mode": "state",
}


def main() -> int:
    payload = build_state_review_payload(SAMPLE_STATE)
    review_input = ReviewInput.model_validate(payload)

    print("--- Normalized State ReviewInput ---", file=sys.stderr)
    print(json.dumps(payload, indent=2, ensure_ascii=False), file=sys.stderr)

    result = run_code_review(SAMPLE_STATE)

    print("--- Code Review Agent Result ---")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
