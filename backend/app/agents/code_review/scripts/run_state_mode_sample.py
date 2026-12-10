from __future__ import annotations

import argparse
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
from code_review_agent.state_input import (
    build_multi_file_state_review_payload,
    build_state_review_payload,
)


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

MULTI_FILE_SAMPLE_STATE = {
    "ticket_id": "BUG-FLTR-303",
    "jira_raw_data": {
        "Ticket Id": "BUG-FLTR-303",
        "Project": "Skyway Flight Booking",
        "Summary": "Customer booking export bypasses tenant validation and unsafe data paths",
        "Description": "The booking export workflow accepts customer and file values across React, JavaScript, PHP, C#, and SQL layers without consistent authorization or input validation.",
        "Status": "In Progress",
        "Type": "security",
        "Priority": "Critical",
        "Due Date": "2026-12-31",
        "Attachment": [],
        "Comments": [{"author": "Security QA", "body": "Cross-tenant booking IDs and arbitrary export paths must be blocked."}],
    },
    "analysis_report": {
        "ticket_id": "BUG-FLTR-303",
        "issue_summary": {
            "reported_problem": "The booking export workflow allows cross-tenant access and unsafe export paths",
            "affected_area": "React booking management, API client, PHP booking query, C# export controller, SQL export procedure",
            "business_impact": "Unauthorized users may read or download other customers' booking records",
            "actual_output": "Customer identifiers and file paths are accepted across multiple layers without consistent authorization",
            "expected_output": "Only the authenticated customer's authorized tenant data is queryable and downloadable",
        },
        "evidence_analysis": {
            "symptoms": ["Cross-tenant booking records may be returned", "Arbitrary export file paths may be requested"],
            "errors": ["Missing tenant authorization", "Dynamic SQL", "Unsafe path use"],
            "observations": ["The React layer sends a customerId directly", "The API client omits tenant headers", "The PHP and SQL layers interpolate user-controlled values"],
            "missing_information": [],
        },
        "root_cause_analysis": {
            "likely_root_cause": "The export workflow lacks end-to-end tenant authorization and input validation across its frontend and backend layers",
            "supporting_evidence": ["CustomerId reaches export requests", "Path and SQL values are not parameterized"],
            "alternative_hypotheses": ["An isolated UI-only defect", "An isolated SQL-only defect"],
            "confidence": {"confidence_level": "high", "explanation": "The evidence spans the UI, API, PHP, C#, and SQL layers"},
        },
        "recommended_action": {
            "primary_recommendation": "Derive tenant/customer identity from server-side authentication and use parameterized SQL and canonical export paths",
            "alternative_actions": ["Temporarily disable booking export until authorization and validation are complete"],
            "risks": ["Cross-tenant data exposure", "SQL injection", "Path traversal", "Sensitive booking export"],
        },
        "verification_plan": {
            "validation_steps": ["Attempt export with another tenant's booking ID", "Attempt SQL quote or wildcard input", "Attempt an export filename containing traversal segments"],
            "expected_results": ["Unauthorized requests are rejected", "Queries use parameters", "Only authorized export files are returned"],
            "regression_checks": ["Valid same-tenant export", "Normal React booking navigation", "Existing C# export formats"],
        },
    },
    "code_analysis_report": {
        "ticket_id": "BUG-FLTR-303",
        "problem_summary": "Booking export is vulnerable to cross-tenant access, SQL injection, and path traversal",
        "investigation_status": "confirmed",
        "code_change_required": True,
        "likely_files": [
            {"file": "src/pages/BookingManagement.jsx", "line_range": "18-34", "score": 1.0, "reason": "The UI forwards a user-selected customerId"},
            {"file": "src/services/bookingApi.js", "line_range": "6-18", "score": 0.99, "reason": "The API client omits tenant authorization context"},
            {"file": "api/bookings.php", "line_range": "12-24", "score": 0.99, "reason": "The PHP query interpolates customer input"},
            {"file": "Admin/BookingExportController.cs", "line_range": "18-34", "score": 0.98, "reason": "The C# controller reads a caller-controlled path"},
            {"file": "database/booking_export.sql", "line_range": "7-22", "score": 0.97, "reason": "The procedure builds dynamic SQL"},
        ],
        "fixes": [
            {"file": "src/pages/BookingManagement.jsx", "start_line": 18, "end_line": 34, "function": "exportBookings", "old_code": "GET /api/bookings/export", "new_code": "POST /api/bookings/export with credentials"},
            {"file": "src/services/bookingApi.js", "start_line": 6, "end_line": 18, "function": "exportBookings", "old_code": "fetch(url)", "new_code": "fetch(url, { credentials: 'include' })"},
            {"file": "api/bookings.php", "start_line": 12, "end_line": 24, "function": "exportBookings", "old_code": "mysqli_query with concatenated SQL", "new_code": "prepared statement with tenant and customer parameters"},
            {"file": "Admin/BookingExportController.cs", "start_line": 18, "end_line": 34, "function": "Export", "old_code": "Path.Combine(exportRoot, fileName)", "new_code": "canonical path containment validation"},
            {"file": "database/booking_export.sql", "start_line": 7, "end_line": 22, "function": "export_customer_bookings", "old_code": "EXEC(@sql)", "new_code": "tenant and customer parameterized SELECT"},
        ],
        "root_cause": {
            "status": "confirmed",
            "file": "src/pages/BookingManagement.jsx",
            "function": "exportBookings",
            "line_range": "18-34",
            "reason": "Authorization, parameterization, and path containment are missing across the export workflow",
            "alternative_causes": [],
        },
        "evidence": [
            {"file": "src/pages/BookingManagement.jsx", "function": "exportBookings", "line_range": "18-34", "snippet": "fetch(`/api/bookings/export?customerId=${customerId}`)", "relationship": "DIRECT_CODE", "reason": "A user-selected customerId reaches the export API", "confidence": 0.99},
            {"file": "src/services/bookingApi.js", "function": "exportBookings", "line_range": "6-18", "snippet": "fetch(url)", "relationship": "DIRECT_CODE", "reason": "No authorization or tenant header is added", "confidence": 0.98},
            {"file": "api/bookings.php", "function": "exportBookings", "line_range": "12-24", "snippet": "WHERE customer_id = '" + "$customerId" + "'", "relationship": "DIRECT_CODE", "reason": "SQL is constructed with untrusted input", "confidence": 0.99},
            {"file": "Admin/BookingExportController.cs", "function": "Export", "line_range": "18-34", "snippet": "Path.Combine(exportRoot, fileName)", "relationship": "DIRECT_CODE", "reason": "A caller-controlled file name can escape the export directory", "confidence": 0.99},
            {"file": "database/booking_export.sql", "function": "export_customer_bookings", "line_range": "7-22", "snippet": "EXEC(@sql)", "relationship": "DIRECT_CODE", "reason": "Dynamic SQL may execute unsafe customer input", "confidence": 0.99},
        ],
        "impact_analysis": {
            "impact_level": "high",
            "affected_screens": ["Booking Management", "Customer Booking Export"],
            "affected_files": ["src/pages/BookingManagement.jsx", "src/services/bookingApi.js", "api/bookings.php", "Admin/BookingExportController.cs", "database/booking_export.sql"],
            "affected_functions": ["exportBookings", "Export", "export_customer_bookings"],
            "affected_includes": [],
            "affected_javascript_files": ["src/services/bookingApi.js"],
        },
        "recommended_fix_strategy": "Enforce server-side tenant authorization, parameterize SQL, and canonicalize export paths",
        "minimum_safe_change": "Validate customerId and fileName and remove dynamic SQL across all export layers",
        "alternative_fix_strategies": ["Disable booking export until authorization is implemented"],
        "potential_risks": ["Cross-tenant data exposure", "SQL injection", "Path traversal", "Sensitive booking export"],
    },
    "code_patch": {
        "ticket_id": "BUG-FLTR-303",
        "patched_files": [
            {"file_path": "src/pages/BookingManagement.jsx", "diff": "- user customerId query\n+ tenant-authorized export request"},
            {"file_path": "src/services/bookingApi.js", "diff": "- fetch(url)\n+ authenticated tenant request"},
            {"file_path": "api/bookings.php", "diff": "- string SQL concatenation\n+ prepared statement"},
            {"file_path": "Admin/BookingExportController.cs", "diff": "- direct Path.Combine\n+ canonical path validation"},
            {"file_path": "database/booking_export.sql", "diff": "- dynamic EXEC(@sql)\n+ parameterized stored procedure"},
        ],
        "patches": [
            {
                "file_path": "src/pages/BookingManagement.jsx",
                "patch": {
                    "summary": "Use server-validated export authorization",
                    "risk": "Medium",
                    "changes": [{
                        "operation": "replace",
                        "old_code": "export async function exportBookings(customerId, bookingId) {\n  const response = await fetch(`/api/bookings/export?customerId=${customerId}&bookingId=${bookingId}`, {\n    method: 'GET',\n  });\n  return response.blob();\n}",
                        "new_code": "export async function exportBookings(bookingId) {\n  const response = await fetch('/api/bookings/export', {\n    method: 'POST',\n    credentials: 'include',\n    headers: { 'Content-Type': 'application/json' },\n    body: JSON.stringify({ bookingId }),\n  });\n\n  if (!response.ok) throw new Error('Unauthorized or invalid booking export');\n  return response.blob();\n}",
                    }],
                },
            },
            {
                "file_path": "src/services/bookingApi.js",
                "patch": {
                    "summary": "Add authenticated tenant API request",
                    "risk": "Medium",
                    "changes": [{
                        "operation": "replace",
                        "old_code": "export async function exportBookings(url) {\n  const response = await fetch(url);\n  return response.blob();\n}",
                        "new_code": "export async function exportBookings(url) {\n  const response = await fetch(url, {\n    credentials: 'include',\n    headers: { 'X-Requested-With': 'XMLHttpRequest' },\n  });\n\n  if (!response.ok) throw new Error('Booking export denied');\n  return response.blob();\n}",
                    }],
                },
            },
            {
                "file_path": "api/bookings.php",
                "patch": {
                    "summary": "Use prepared SQL and server-derived tenant identity",
                    "risk": "High",
                    "changes": [{
                        "operation": "replace",
                        "old_code": "$customerId = $_GET['customerId'];\n$sql = \"SELECT * FROM bookings WHERE customer_id = '$customerId'\";\n$result = mysqli_query($conn, $sql);",
                        "new_code": "$customerId = filter_input(INPUT_POST, 'customerId', FILTER_VALIDATE_INT);\n$tenantId = $_SESSION['tenant_id'] ?? null;\nif (!$customerId || !$tenantId) {\n    http_response_code(403);\n    exit('Invalid booking export request');\n}\n\n$stmt = $conn->prepare(\n    'SELECT * FROM bookings WHERE customer_id = ? AND tenant_id = ?'\n);\n$stmt->bind_param('ii', $customerId, $tenantId);\n$stmt->execute();\n$result = $stmt->get_result();",
                    }],
                },
            },
            {
                "file_path": "Admin/BookingExportController.cs",
                "patch": {
                    "summary": "Contain export file paths beneath the canonical export root",
                    "risk": "High",
                    "changes": [{
                        "operation": "replace",
                        "old_code": "public IActionResult Export(string fileName)\n{\n    var filePath = Path.Combine(exportRoot, fileName);\n    return PhysicalFile(filePath, \"application/octet-stream\", fileName);\n}",
                        "new_code": "public IActionResult Export(string fileName)\n{\n    var safeName = Path.GetFileName(fileName);\n    if (string.IsNullOrWhiteSpace(safeName) || safeName != fileName)\n        return BadRequest();\n\n    var root = Path.GetFullPath(exportRoot);\n    var fullPath = Path.GetFullPath(Path.Combine(root, safeName));\n    if (!fullPath.StartsWith(root + Path.DirectorySeparatorChar, StringComparison.Ordinal))\n        throw new UnauthorizedAccessException();\n\n    return PhysicalFile(fullPath, \"application/octet-stream\", safeName);\n}",
                    }],
                },
            },
            {
                "file_path": "database/booking_export.sql",
                "patch": {
                    "summary": "Replace dynamic SQL with tenant-scoped parameterized queries",
                    "risk": "High",
                    "changes": [{
                        "operation": "replace",
                        "old_code": "CREATE PROCEDURE export_customer_bookings\n  @customer_id NVARCHAR(100),\n  @sql NVARCHAR(4000)\nAS\nBEGIN\n  SET @sql = 'SELECT * FROM bookings WHERE customer_id = ''' + @customer_id + '''';\n  EXEC(@sql);\nEND",
                        "new_code": "CREATE PROCEDURE export_customer_bookings\n  @tenant_id BIGINT,\n  @customer_id BIGINT\nAS\nBEGIN\n  SET NOCOUNT ON;\n\n  SELECT booking_id, booking_ref, customer_id, tenant_id\n  FROM bookings\n  WHERE tenant_id = @tenant_id\n    AND customer_id = @customer_id\n  OPTION (RECOMPILE);\nEND",
                    }],
                },
            },
        ],
        "patch_applied": True,
        "status": "WAITING_APPROVAL",
        "validation": {"source": "mixed", "match_count": 5, "structural_warnings": [], "model_errors": []},
        "remaining_fixes": [],
    },
    "needs_code_change": True,
    "code_review_input_mode": "state",
}


def merge_result_into_langgraph_state(state: dict, result: dict) -> dict:
    """Build the effective AgentState update produced by a LangGraph node merge."""
    merged = dict(state)

    existing_logs = merged.get("logs")
    if not isinstance(existing_logs, list):
        existing_logs = []
    merged["logs"] = existing_logs + list(result.get("logs") or [])

    existing_completed = merged.get("completed_steps")
    if not isinstance(existing_completed, list):
        existing_completed = []
    merged["completed_steps"] = list(dict.fromkeys(existing_completed + list(result.get("completed_steps") or [])))

    existing_step_outputs = merged.get("step_outputs")
    if not isinstance(existing_step_outputs, dict):
        existing_step_outputs = {}
    merged["step_outputs"] = {**existing_step_outputs, **(result.get("step_outputs") or {})}

    for key in (
        "review_feedback",
        "current_step",
        "pending_approval",
        "approval_next",
        "error",
        "needs_code_change",
        "route",
        "decision_reason",
    ):
        if key in result:
            merged[key] = result[key]

    return merged


def extract_code_review_state(langgraph_state: dict) -> dict:
    """Return only fields written or updated for the Code Review agent."""
    step_outputs = langgraph_state.get("step_outputs")
    code_review_step_output = (
        step_outputs.get("code_review")
        if isinstance(step_outputs, dict)
        else None
    )

    code_review_logs = [
        log for log in list(langgraph_state.get("logs") or [])
        if "Code Review Agent" in str(log)
    ]

    return {
        "review_feedback": langgraph_state.get("review_feedback"),
        "step_outputs": {"code_review": code_review_step_output},
        "logs": code_review_logs,
        "completed_steps": ["code_review"],
        "current_step": langgraph_state.get("current_step"),
        "pending_approval": langgraph_state.get("pending_approval"),
        "approval_next": langgraph_state.get("approval_next"),
        "error": langgraph_state.get("error"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a direct Code Review Agent state-mode sample")
    parser.add_argument("--sample", choices=("single", "multi"), default="single", help="Select single-file or 5-file state sample")
    parser.add_argument("--output", type=Path, default=None, help="Write the complete state input and review result to a JSON report")
    parser.add_argument("--print-state", action="store_true", help="Print the effective LangGraph AgentState after Code Review")
    parser.add_argument("--state-only", "--code-review-only", dest="state_only", action="store_true", help="Print or save only Code Review Agent LangGraph state fields")
    parser.add_argument("--state-output", type=Path, default=None, help="Save the Code Review Agent LangGraph state to a file")
    args = parser.parse_args()

    state = MULTI_FILE_SAMPLE_STATE if args.sample == "multi" else SAMPLE_STATE
    if args.sample == "multi":
        payload = build_multi_file_state_review_payload(state)
    else:
        payload = build_state_review_payload(state)
    review_input = ReviewInput.model_validate(payload)

    if args.sample == "multi":
        expected_files = [
            "src/pages/BookingManagement.jsx",
            "src/services/bookingApi.js",
            "api/bookings.php",
            "Admin/BookingExportController.cs",
            "database/booking_export.sql",
        ]
        actual_files = [region.file for region in review_input.changed_regions]
        if actual_files != expected_files:
            raise RuntimeError(
                f"Multi-file sample normalized unexpectedly: expected {expected_files}, got {actual_files}"
            )
        empty_regions = [region.file for region in review_input.changed_regions
                         if not region.before_code.strip() or not region.after_code.strip()]
        if empty_regions:
            raise RuntimeError(f"Multi-file sample has incomplete code regions: {empty_regions}")
        print("--- Multi-file sample validation: 5 complete changed regions ---", file=sys.stderr)

    if not args.state_only:
        print("--- Normalized State ReviewInput ---", file=sys.stderr)
        print(json.dumps(payload, indent=2, ensure_ascii=False), file=sys.stderr)

    result = run_code_review(state)

    if not args.state_only:
        print("--- Code Review Agent Result ---")
        print(json.dumps(result, indent=2, ensure_ascii=False))

    langgraph_state = merge_result_into_langgraph_state(state, result)
    code_review_state = extract_code_review_state(langgraph_state)

    if args.state_only:
        print("--- Code Review Agent LangGraph State Only ---")
        print(json.dumps(code_review_state, indent=2, ensure_ascii=False))

    if args.state_output:
        args.state_output.parent.mkdir(parents=True, exist_ok=True)
        args.state_output.write_text(
            json.dumps(code_review_state, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"--- Code Review Agent LangGraph state: {args.state_output} ---", file=sys.stderr)

    if args.print_state:
        print("--- Effective LangGraph AgentState after Code Review ---", file=sys.stderr)
        print(json.dumps(langgraph_state, indent=2, ensure_ascii=False), file=sys.stderr)

    if args.output:
        report = {
            "ticketId": state.get("ticket_id", ""),
            "stateMode": "state",
            "inputState": state,
            "normalizedReviewInput": payload,
            "codeReviewAgentResult": result,
            "langGraphStateAfterCodeReview": langgraph_state,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"--- Complete 5-file state-mode report: {args.output} ---", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
