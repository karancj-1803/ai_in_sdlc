import pytest

from code_review_agent.models import ReviewInput
from code_review_agent.state_input import build_multi_file_state_review_payload, build_state_review_payload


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


def test_multi_file_code_patch_includes_full_applied_source_for_every_file(tmp_path):
    full_sources = {
        "src/pages/Payment.jsx": "const unchangedPaymentHelper = true;\nif (normalizedCoupon === 'SKY20') { applyDiscount(); }\n",
        "src/pages/ReviewBooking.jsx": "const unchangedBookingHelper = true;\nconst discountPercent = couponCode === 'SKY20' ? 20 : 0;\n",
        "src/services/bookingService.js": "const unchangedAmountHelper = true;\nthrow new Error('Invalid booking amount');\n",
    }
    for file_name, source in full_sources.items():
        source_file = tmp_path / file_name
        source_file.parent.mkdir(parents=True, exist_ok=True)
        source_file.write_text(source, encoding="utf-8")

    state = {
        "ticket_id": "BUG-FLTR-202",
        "jira_raw_data": {
            "Ticket Id": "BUG-FLTR-202",
            "Summary": "Fix discount and booking totals",
            "Description": "Three checkout files need consistent coupon and amount validation.",
        },
        "analysis_report": {
            "issue_summary": {
                "reported_problem": "Discount and booking totals are inconsistent",
                "affected_area": "Payment and booking",
                "actual_output": "Invalid discount and amount values are accepted",
                "expected_output": "Only valid coupons and valid booking amounts are used",
            },
        },
        "code_analysis_report": {
            "ticket_id": "BUG-FLTR-202",
            "repo_root": str(tmp_path),
            "problem_summary": "Checkout data is not validated consistently",
            "root_cause": {
                "status": "confirmed",
                "file": "src/pages/Payment.jsx",
                "function": "applyCoupon",
                "line_range": "7-14",
                "reason": "Coupon and total validation are missing",
            },
            "fixes": [
                {"file": "src/pages/Payment.jsx", "start_line": 7, "end_line": 14,
                 "old_code": "if (couponCode.trim())", "new_code": "if (normalizedCoupon === 'SKY20')"},
                {"file": "src/pages/ReviewBooking.jsx", "start_line": 12, "end_line": 17,
                 "old_code": "const discountPercent = Number(sessionStorage.getItem('discount'))", "new_code": "const discountPercent = couponCode === 'SKY20' ? 20 : 0"},
                {"file": "src/services/bookingService.js", "start_line": 15, "end_line": 22,
                 "old_code": "const finalAmount = numericAmount > 0 ? numericAmount : 4850", "new_code": "throw new Error('Invalid booking amount')"},
            ],
            "evidence": [],
            "recommended_fix_strategy": "Validate coupon and monetary values consistently",
        },
        "code_patch": {
            "ticket_id": "BUG-FLTR-202",
            "patched_files": [
                {"file_path": "src/pages/Payment.jsx", "diff": "- invalid coupon\n+ validated coupon"},
                {"file_path": "src/pages/ReviewBooking.jsx", "diff": "- browser discount\n+ allowlisted discount"},
                {"file_path": "src/services/bookingService.js", "diff": "- fallback amount\n+ amount validation"},
            ],
            "patches": [
                {"file_path": "src/pages/Payment.jsx", "patch": {"summary": "Validate coupon", "risk": "Low", "changes": [{"operation": "replace", "old_code": "if (couponCode.trim())", "new_code": "if (normalizedCoupon === 'SKY20')"}]}},
                {"file_path": "src/pages/ReviewBooking.jsx", "patch": {"summary": "Use allowlisted discount", "risk": "Low", "changes": [{"operation": "replace", "old_code": "const discountPercent = Number(sessionStorage.getItem('discount'))", "new_code": "const discountPercent = couponCode === 'SKY20' ? 20 : 0"}]}},
                {"file_path": "src/services/bookingService.js", "patch": {"summary": "Reject invalid amount", "risk": "Low", "changes": [{"operation": "replace", "old_code": "const finalAmount = numericAmount > 0 ? numericAmount : 4850", "new_code": "throw new Error('Invalid booking amount')"}]}},
            ],
            "patch_applied": True,
        },
    }

    payload = build_multi_file_state_review_payload(state)
    review_input = ReviewInput.model_validate(payload)

    assert len(review_input.changed_regions) == 3
    assert [region.file for region in review_input.changed_regions] == [
        "src/pages/Payment.jsx",
        "src/pages/ReviewBooking.jsx",
        "src/services/bookingService.js",
    ]
    assert [region.after_code for region in review_input.changed_regions] == list(full_sources.values())
    assert review_input.patch_applied is True
    assert "validated coupon" in review_input.changed_regions[0].patch


def test_code_analysis_repository_matches_applied_patch_root(tmp_path, monkeypatch):
    applied_root = tmp_path / "applied-demo"
    applied_file = applied_root / "src" / "App.jsx"
    applied_file.parent.mkdir(parents=True)
    applied_file.write_text("export default function App() { return <main>Patched source</main> }\n", encoding="utf-8")

    env_root = tmp_path / "other-demo"
    env_file = env_root / "src" / "App.jsx"
    env_file.parent.mkdir(parents=True)
    env_file.write_text("export default function App() { return <main>Wrong source</main> }\n", encoding="utf-8")

    state_root = tmp_path / "wrong-root"
    monkeypatch.setenv("BASE_ROOT_DIRECTORY", str(env_root))

    state = {
        "ticket_id": "ENV-1",
        "repo_root": str(state_root),
        "jira_raw_data": {"Ticket Id": "ENV-1", "Summary": "Verify root"},
        "analysis_report": {},
        "code_analysis_report": {"repo_root": str(applied_root)},
        "code_patch": {
            "patched_files": [{"file_path": "src/App.jsx", "diff": "- old\n+ new"}],
            "patches": [{"file_path": "src/App.jsx", "patch": {"changes": [{"old_code": "old", "new_code": "new"}]}}],
            "patch_applied": True,
        },
    }

    payload = build_multi_file_state_review_payload(state)
    review_input = ReviewInput.model_validate(payload)

    assert len(review_input.changed_regions) == 1
    assert review_input.changed_regions[0].file == "src/App.jsx"
    assert "Patched source" in review_input.changed_regions[0].after_code
    assert "Wrong source" not in review_input.changed_regions[0].after_code


def test_multi_file_payload_uses_full_applied_source_file(tmp_path):
    source_file = tmp_path / "src" / "App.jsx"
    source_file.parent.mkdir(parents=True)
    source_file.write_text("export default function App() { return <main>Fixed</main> }\n", encoding="utf-8")

    state = {
        "ticket_id": "DUM-32",
        "repo_root": str(tmp_path),
        "jira_raw_data": {
            "Ticket Id": "DUM-32",
            "Summary": "Fix task due dates",
        },
        "analysis_report": {},
        "code_analysis_report": {
            "ticket_id": "DUM-32",
            "repo_root": str(tmp_path),
            "root_cause": {"status": "confirmed", "file": "src/App.jsx", "reason": "Wrong task property"},
        },
        "code_patch": {
            "ticket_id": "DUM-32",
            "patched_files": [{"file_path": "src/App.jsx", "diff": "- deadline\n+ dueDate"}],
            "patches": [{
                "file_path": "src/App.jsx",
                "patch": {"changes": [{"operation": "replace", "old_code": "deadline", "new_code": "dueDate"}]},
            }],
            "patch_applied": True,
        },
    }

    payload = build_multi_file_state_review_payload(state)
    review_input = ReviewInput.model_validate(payload)

    assert len(review_input.changed_regions) == 1
    region = review_input.changed_regions[0]
    assert region.file == "src/App.jsx"
    assert "Fixed" in region.after_code
    assert "return <main>Fixed</main>" in region.after_code


def test_multi_file_payload_does_not_fall_back_to_patch_hunks(tmp_path):
    state = {
        "ticket_id": "FULL-SOURCE-1",
        "repo_root": str(tmp_path),
        "jira_raw_data": {"Ticket Id": "FULL-SOURCE-1", "Summary": "Review the full patched file"},
        "code_analysis_report": {"repo_root": str(tmp_path)},
        "code_patch": {
            "patch_applied": True,
            "patched_files": [{"file_path": "src/App.jsx", "diff": "- old\n+ fixed"}],
            "patches": [{
                "file_path": "src/App.jsx",
                "patch": {"changes": [{"old_code": "old", "new_code": "fixed"}]},
            }],
        },
    }

    with pytest.raises(ValueError, match="Full patched source file was not found"):
        build_multi_file_state_review_payload(state)


def test_multi_file_payload_requires_patch_to_be_applied(tmp_path):
    state = {
        "ticket_id": "UNAPPLIED-1",
        "repo_root": str(tmp_path),
        "code_analysis_report": {"repo_root": str(tmp_path)},
        "code_patch": {
            "patch_applied": False,
            "patched_files": [{"file_path": "src/App.jsx", "diff": "- old\n+ fixed"}],
        },
    }

    with pytest.raises(ValueError, match="approved Code Development patch to be applied"):
        build_multi_file_state_review_payload(state)
