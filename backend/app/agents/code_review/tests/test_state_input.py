from code_review_agent.models import ReviewInput
from code_review_agent.state_input import build_state_review_payload


def test_state_payload_normalizes_upstream_agent_data():
    state = {
        "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
        "jira_raw_data": {
            "Ticket Id": "SLAC-BIG-NUMBER-CONVERSION",
            "Summary": "Large SLAC values cause overflow",
            "Description": "SLAC totals exceed the CInt range.",
            "Type": "functional",
            "Priority": "High",
        },
        "analysis_report": {
            "issue_summary": {
                "reported_problem": "Large SLAC values cause numeric overflow",
                "affected_area": "list_com.inc",
                "actual_output": "CInt raises an overflow error",
                "expected_output": "Large SLAC values are accumulated correctly",
            },
            "evidence_analysis": {
                "observations": ["CInt has a restricted range"],
                "symptoms": ["Conversion fails"],
            },
            "root_cause_analysis": {
                "likely_root_cause": "CInt is unsuitable for large SLAC totals",
                "alternative_hypotheses": ["String formatting issue"],
            },
            "recommended_action": {
                "primary_recommendation": "Replace CInt with CLng",
                "alternative_actions": ["Use a validated decimal conversion"],
                "risks": ["Large values outside Long range still need handling"],
            },
            "verification_plan": {
                "validation_steps": ["Add a large SLAC value"],
                "expected_results": ["No overflow occurs"],
            },
        },
        "code_analysis_report": {
            "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
            "repo_root": r"C:\workspace",
            "problem_summary": "SLAC overflow",
            "likely_files": [{
                "file": "list_com.inc",
                "line_range": "4314-4316",
                "score": 1.0,
                "reason": "CInt conversion is in the accumulation block",
            }],
            "root_cause": {
                "status": "confirmed",
                "file": "list_com.inc",
                "function": "UpdateSLAC",
                "line_range": "4314-4316",
                "reason": "CInt can overflow",
                "alternative_causes": [],
            },
            "evidence": [{
                "file": "list_com.inc",
                "function": "UpdateSLAC",
                "line_range": "4314-4316",
                "snippet": "strTotalSLAC = strTotalSLAC + CInt(sSlac)",
                "relationship": "DIRECT_CODE",
                "reason": "Restricted conversion",
                "confidence": 0.99,
            }],
            "recommended_fix_strategy": "Replace CInt with CLng",
            "minimum_safe_change": "Change only the conversion call",
            "alternative_fix_strategies": ["Validate before conversion"],
            "potential_risks": ["A Long range overflow remains possible"],
            "impact_analysis": {
                "impact_level": "high",
                "affected_files": ["list_com.inc"],
            },
        },
        "code_patch": {
            "ticket_id": "SLAC-BIG-NUMBER-CONVERSION",
            "patched_files": [{
                "file_path": "list_com.inc",
                "diff": "- CInt(sSlac)\n+ CLng(sSlac)",
            }],
            "patch": {
                "summary": "Use CLng",
                "risk": "Low",
                "changes": [{
                    "operation": "replace",
                    "old_code": "strTotalSLAC = strTotalSLAC + CInt(sSlac)",
                    "new_code": "strTotalSLAC = strTotalSLAC + CLng(sSlac)",
                }],
            },
        },
    }

    payload = build_state_review_payload(state)
    review_input = ReviewInput.model_validate(payload)

    assert review_input.ticket.id == "SLAC-BIG-NUMBER-CONVERSION"
    assert review_input.ticket.summary.startswith("Large SLAC")
    assert review_input.ticket.expected_output
    assert review_input.root_cause.file == "list_com.inc"
    assert review_input.changed_region.file == "list_com.inc"
    assert "CInt(sSlac)" in review_input.changed_region.before_code
    assert "CLng(sSlac)" in review_input.changed_region.after_code
    assert review_input.changed_region.line_start == 4314
    assert review_input.changed_region.line_end == 4316
    assert review_input.verification_plan["validation_steps"] == ["Add a large SLAC value"]
