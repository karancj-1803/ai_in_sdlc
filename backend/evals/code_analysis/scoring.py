"""Score one Code Analysis report against the known answer for a ticket."""
import re

MAX_RANGE_LINES = 15  # a wider range does not locate the defect


def score_case(report: dict, expected: dict) -> dict:
    problem = (report or {}).get("single_problem_file") or {}
    file_hit = str(problem.get("file", "")).replace("\\", "/") == expected["file"]

    numbers = [int(n) for n in re.findall(r"\d+", str(problem.get("line_range", "")))]
    start, end = (numbers[0], numbers[-1]) if numbers else (0, -1)
    line_overlap = (file_hit and start <= expected["bug_line"] <= end
                    and end - start < MAX_RANGE_LINES)

    fix = str(problem.get("code_fix_suggestion", ""))
    # Text check only: it shows the needed change is present, not that the fix runs.
    fix_matches = file_hit and all(re.search(p, fix) for p in expected["fix_patterns"])

    return {
        "file_hit": file_hit,
        "line_overlap": line_overlap,
        "change_flag_correct": (report or {}).get("code_change_required") is expected["change_required"],
        "fix_matches": fix_matches,
    }
