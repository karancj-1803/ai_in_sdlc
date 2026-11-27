import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from app.agents.code_development import run_code_development

TARGET = BACKEND / "app" / "test_file" / "AWB_Information.asp"
REPORT = BACKEND / "code_developement_report.txt"

original = TARGET.read_bytes()

cases = [
    {
        "number": 1,
        "type": "Syntactical error",
        "name": "Missing End Sub in lc_INTLCheck",
        "severity": "High",
        "line_range": "19-23",
        "bug_old": "\tSub lc_INTLCheck(domesticAwb,referenceAwb,sIntl)\n\t\t If domesticAwb Then\n\t\t\tResponse.Write \" checked \"\n\t\t End If\n\tEnd Sub",
        "bug_new": "\tSub lc_INTLCheck(domesticAwb,referenceAwb,sIntl)\n\t\t If domesticAwb Then\n\t\t\tResponse.Write \" checked \"\n\t\t End If",
        "snippet": "\tSub lc_INTLCheck(domesticAwb,referenceAwb,sIntl)\n\t\t If domesticAwb Then\n\t\t\tResponse.Write \" checked \"\n\t\t End If",
        "fix": "\tSub lc_INTLCheck(domesticAwb,referenceAwb,sIntl)\n\t\t If domesticAwb Then\n\t\t\tResponse.Write \" checked \"\n\t\t End If\n\tEnd Sub",
    },
    {
        "number": 2,
        "type": "Logical error",
        "name": "Incorrect field protection default",
        "severity": "High",
        "line_range": "30-32",
        "bug_old": "\tFunction lc_ProtectField(blnval)\n\t\tlc_ProtectField = True\n\tEnd Function",
        "bug_new": "\tFunction lc_ProtectField(blnval)\n\t\tlc_ProtectField = False\n\tEnd Function",
        "snippet": "\tFunction lc_ProtectField(blnval)\n\t\tlc_ProtectField = False\n\tEnd Function",
        "fix": "\tFunction lc_ProtectField(blnval)\n\t\tlc_ProtectField = True\n\tEnd Function",
    },
    {
        "number": 3,
        "type": "Functional error",
        "name": "Forwarding Bill of Waybill condition reversed",
        "severity": "Medium",
        "line_range": "384-388",
        "bug_old": 'If strFwbO = "Yes" Then',
        "bug_new": 'If strFwbO = "No" Then',
        "snippet": 'If strFwbO = "No" Then',
        "fix": 'If strFwbO = "Yes" Then',
    },
    {
        "number": 4,
        "type": "Syntactical error",
        "name": "Missing End Function in lc_setLineBreak",
        "severity": "High",
        "line_range": "10-12",
        "bug_old": "\tFunction lc_setLineBreak(obj)\n\tEnd Function",
        "bug_new": "\tFunction lc_setLineBreak(obj)",
        "snippet": "\tFunction lc_setLineBreak(obj)",
        "fix": "\tFunction lc_setLineBreak(obj)\n\tEnd Function",
    },
]

records = []

try:
    for case in cases:
        TARGET.write_bytes(original)
        text = TARGET.read_text(encoding="utf-8")
        if case["bug_old"] not in text:
            records.append({
                "number": case["number"], "type": case["type"], "name": case["name"], "severity": case["severity"],
                "run_report": "FAIL - original bug condition was not found.",
                "output": "",
            })
            continue

        text = text.replace(case["bug_old"], case["bug_new"], 1)
        TARGET.write_text(text, encoding="utf-8", newline="")

        state = {
            "code_analysis_report": {
                "ticket_id": f"CD-TEST-{case['number']:03d}",
                "repo_root": str(TARGET.parent),
                "code_change_required": True,
                "likely_files": [{
                    "file": "AWB_Information.asp",
                    "line_range": case["line_range"],
                    "score": 1.0,
                    "keywords": ["VBScript", "AWB"],
                    "reason": "Controlled defect in the dummy ASP file",
                }],
                "single_problem_file": {
                    "snippet": case["snippet"],
                    "code_fix_suggestion": case["fix"],
                    "route_decision": "code_development",
                },
                "summary": case["name"],
                "affected_area": "AWB_Information.asp",
                "root_cause_analysis": {"likely_root_cause": case["name"]},
                "key_findings": [case["type"]],
                "recommended_action": {"primary_recommendation": case["fix"]},
            }
        }

        try:
            result = run_code_development(state)
            output = {
                "status": result.get("status"),
                "error": result.get("error"),
                "current_step": result.get("current_step"),
                "pending_approval": result.get("pending_approval"),
                "approval_next": result.get("approval_next"),
                "code_patch": result.get("code_patch"),
                "diff": result.get("diff"),
                "structural_validation": result.get("structural_validation"),
            }
            passed = result.get("error") is None and result.get("code_patch") is not None
            records.append({
                "number": case["number"],
                "type": case["type"],
                "name": case["name"],
                "severity": case["severity"],
                "run_report": "PASS" if passed else "FAIL",
                "output": json.dumps(output, indent=2, ensure_ascii=False),
            })
        except Exception as exc:
            records.append({
                "number": case["number"], "type": case["type"], "name": case["name"], "severity": case["severity"],
                "run_report": "FAIL",
                "output": f"Unhandled exception: {type(exc).__name__}: {exc}",
            })

    # Strict contract negative test
    TARGET.write_bytes(original)
    result = run_code_development({"code_analysis_report": {"ticket_id": "CD-TEST-005", "repo_root": str(BACKEND), "likely_files": [], "single_problem_file": {}, "code_change_required": True}})
    records.append({
        "number": 5,
        "type": "Negative input validation",
        "name": "Missing likely files",
        "severity": "Medium",
        "run_report": "PASS" if result.get("error") else "FAIL",
        "output": json.dumps({"error": result.get("error"), "code_patch": result.get("code_patch")}, indent=2),
    })

    # Path containment negative test
    result = run_code_development({
        "code_analysis_report": {
            "ticket_id": "CD-TEST-006",
            "repo_root": str(BACKEND),
            "code_change_required": True,
            "likely_files": [{"file": "../../outside.asp", "line_range": "1-10"}],
            "single_problem_file": {"snippet": "test", "code_fix_suggestion": "fixed"},
        }
    })
    records.append({
        "number": 6,
        "type": "Negative security validation",
        "name": "Repository escape path rejected",
        "severity": "Critical",
        "run_report": "PASS" if result.get("error") and "outside the repository" in result.get("error") else "FAIL",
        "output": json.dumps({"error": result.get("error"), "code_patch": result.get("code_patch")}, indent=2),
    })
finally:
    TARGET.write_bytes(original)

lines = [
    "CODE DEVELOPMENT AGENT TEST REPORT",
    "=================================",
    f"Test target: {TARGET}",
    "Dummy file restored after every scenario: YES",
    "",
]
for record in records:
    lines.extend([
        f"Test case number: {record['number']}",
        f"Test case type: {record['type']}",
        f"Test case name: {record['name']}",
        f"Test case severity: {record['severity']}",
        f"Test case run report: {record['run_report']}",
        "The output generated:",
        record["output"],
        "",
    ])

REPORT.write_text("\n".join(lines), encoding="utf-8")
print(f"Report written to: {REPORT}")
print(f"Total cases: {len(records)}")
print(f"Passed: {sum(r['run_report'] == 'PASS' for r in records)}")
print(f"Failed: {sum(r['run_report'] == 'FAIL' for r in records)}")
