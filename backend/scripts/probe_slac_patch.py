import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.agents.code_development import CodingAgent, PatchProposal

TARGET = Path(r"C:\Users\2000207829\Downloads\jira-agent-main\jira-agent-main\backend\app\test_file\list_com.inc")

old_code = '\t\t\t\t\tIf sSlac <> "" Then\n\t\t\t\t\t\tstrTotalSLAC = strTotalSLAC + CInt(sSlac) \n\t\t\t\t\tEnd If'
new_code = '\t\t\t\t\tIf sSlac <> "" Then\n\t\t\t\t\t\tstrTotalSLAC = strTotalSLAC + CLng(sSlac) \n\t\t\t\t\tEnd If'

patch = PatchProposal.model_validate({
    "summary": "Convert CInt to CLng",
    "risk": "Low",
    "changes": [{
        "operation": "replace",
        "old_code": old_code,
        "new_code": new_code,
    }],
})

agent = CodingAgent()
print(agent.validate_patch(patch, TARGET).model_dump())
print(agent._find_flexible_match(agent._normalize_newlines(TARGET.read_text(encoding="utf-8")), agent._normalize_newlines(old_code))[2])
