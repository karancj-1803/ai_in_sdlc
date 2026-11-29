from __future__ import annotations

import json
import re
from pathlib import Path

from code_review_agent.models import Finding


_BLOCK_PAIRS = (
    (re.compile(r"(?i)^\s*If\b.*\bThen\s*$"), re.compile(r"(?i)^\s*End\s+If\b"), "End If", "Missing ASP If closure"),
    (re.compile(r"(?i)^\s*For\b"), re.compile(r"(?i)^\s*Next\b"), "Next", "Missing ASP For loop closure"),
    (re.compile(r"(?i)^\s*Do\b"), re.compile(r"(?i)^\s*Loop\b"), "Loop", "Missing ASP Do loop closure"),
    (re.compile(r"(?i)^\s*Select\s+Case\b"), re.compile(r"(?i)^\s*End\s+Select\b"), "End Select", "Missing ASP Select Case closure"),
    (re.compile(r"(?i)^\s*Function\s+[A-Za-z_]"), re.compile(r"(?i)^\s*End\s+Function\b"), "End Function", "Missing ASP Function closure"),
    (re.compile(r"(?i)^\s*(?:Public\s+|Private\s+|Friend\s+)?Sub\s+[A-Za-z_]"), re.compile(r"(?i)^\s*End\s+Sub\b"), "End Sub", "Missing ASP Sub closure"),
)


class StaticAnalyzer:
    def __init__(self, standards_profile: str = "classic-asp-team") -> None:
        self.profile = standards_profile

    def analyze(self, file_path: str, code: str) -> list[Finding]:
        extension = Path(file_path).suffix.lower()
        language = extension.lstrip(".") or "unknown"
        findings: list[Finding] = []
        findings.extend(self._common_findings(file_path, code))

        if language in {"asp", "inc", "vbs"}:
            findings.extend(self._asp_findings(file_path, code))
        if language == "js":
            findings.extend(self._javascript_findings(file_path, code))
        if language in {"xml", "xsl"}:
            findings.extend(self._xml_findings(file_path, code, language))
        if language in {"ts", "tsx", "jsx"}:
            findings.extend(self._typescript_findings(file_path, code))
        if language == "java":
            findings.extend(self._java_findings(file_path, code))

        return self._deduplicate(findings)

    def _common_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        for index, line in enumerate(code.splitlines(), start=1):
            stripped = line.strip()
            if re.search(r"(?i)(password|pwd|api[_ -]?key|secret)\s*={1}\s*[\"'][^\"']+[\"']", stripped):
                findings.append(Finding(severity="CRITICAL", category="security", title="Hardcoded credential", description="A credential or secret appears to be hardcoded.", file=file_path, line=index, recommendation="Move the secret to a secure configuration or secret store.", source="static"))
        return findings

    def _asp_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        lines = code.splitlines()

        for opener, closer, required_closer, title in _BLOCK_PAIRS:
            opens = sum(1 for line in lines if opener.search(line))
            closes = sum(1 for line in lines if closer.search(line))
            if opens > closes:
                line = next((i for i, line in enumerate(lines, start=1) if opener.search(line)), 1)
                findings.append(Finding(severity="CRITICAL", category="syntax", title=title, description=f"The supplied code has {opens} opening block(s) but only {closes} matching closing block(s).", file=file_path, line=line, recommendation=f"Add the matching {required_closer} block.", source="static"))

        joined_code = "\n".join(lines)
        if re.search(r"(?is)\b(SELECT|UPDATE|DELETE|INSERT)\b.{0,300}Request\s*\(", joined_code):
            if re.search(r"(?is)\b(SELECT|UPDATE|DELETE|INSERT)\b.{0,300}(&|\+|concat)", joined_code):
                for index, line in enumerate(lines, start=1):
                    if re.search(r"(?i)\b(SELECT|UPDATE|DELETE|INSERT)\b", line):
                        findings.append(Finding(severity="CRITICAL", category="security", title="SQL Injection Risk", description="SQL text appears to use or concatenate a Request value.", file=file_path, line=index, recommendation="Use parameterized ADO queries and validate the request value.", source="static"))
                        break

        if re.search(r"(?i)(\.loadXML\s*\(|LoadXML|Load\s*\(|CreateObject\s*\([^)]*DOMDocument)", joined_code):
            if not re.search(r"(?i)(ParseError|parseError|IsObject\s*\(|documentElement\s+Is\s+Nothing)", joined_code):
                findings.append(Finding(severity="CRITICAL", category="validation", title="XML parse validation may be missing", description="XML loading or DOM creation occurs without ParseError and object/documentElement guards.", file=file_path, line=1, recommendation="Check IsObject, ParseError, and documentElement before XML dereferencing.", source="static"))

        for index, line in enumerate(lines, start=1):
            stripped = line.strip()
            if re.search(r"(?i)\b(SELECT|UPDATE|DELETE|INSERT)\b.*[\"']\s*&\s*Request\s*\(", " ".join(lines[max(0, index - 3):index + 2]), re.IGNORECASE):
                findings.append(Finding(severity="CRITICAL", category="security", title="SQL Injection Risk", description="SQL text appears to concatenate a Request value.", file=file_path, line=index, recommendation="Use parameterized ADO queries and validate the request value.", source="static"))
                break

            if re.search(r"(?i)\.documentElement\s*\.\s*select(?:Nodes|SingleNode)", stripped):
                guarded = any(re.search(r"(?i)IsObject\s*\(|documentElement\s+Is\s+Nothing|ParseError", context) for context in lines[max(0, index - 5):index])
                if not guarded:
                    findings.append(Finding(severity="CRITICAL", category="validation", title="Unsafe XML dereference", description="XML documentElement is used without sufficient object or ParseError guards.", file=file_path, line=index, recommendation="Guard IsObject(objXML), documentElement Is Nothing, and ParseError before dereferencing.", source="static"))

            if re.search(r"(?i)\bServer\.CreateObject\s*\(", stripped) and index + 1 < len(lines) + 1:
                nearby = "\n".join(lines[index - 1:min(len(lines), index + 5)])
                if not re.search(r"(?i)IsObject\s*\(", nearby):
                    findings.append(Finding(severity="HIGH", category="validation", title="COM object validation may be missing", description="A Server.CreateObject call may not be followed by an IsObject check.", file=file_path, line=index, recommendation="Validate the COM object with IsObject and Nothing checks.", source="static"))

            if re.search(r"(?i)(ado(db)?\.(recordset|connection)|CreateObject\s*\([\"']ADODB\.)", stripped, re.IGNORECASE):
                pass

        if re.search(r"(?i)\bADODB\.(Connection|Recordset)\b", code) or re.search(r"(?i)CreateObject\s*\([\"']ADODB", code) or re.search(r"(?i)Application\s*\([\"']ADODB\.", code):
            recordset_declaration = re.search(r"(?i)\b(objRS|objRecordset|rs)\b", code)
            if recordset_declaration:
                declaration_line = code[:recordset_declaration.start()].count("\n") + 1
                remainder = code[recordset_declaration.start():]
                if not re.search(r"(?i)(\.Close\s*\(|set\s+.*=\s*Nothing)", remainder):
                    findings.append(Finding(severity="HIGH", category="database", title="Recordset cleanup may be missing", description="An ADODB recordset appears without cleanup in the supplied block.", file=file_path, line=declaration_line, recommendation="Close the recordset and set it to Nothing.", source="static"))

            connection_declaration = re.search(r"(?i)\b(objConn|objConnection|conn)\b", code)
            if connection_declaration:
                declaration_line = code[:connection_declaration.start()].count("\n") + 1
                remainder = code[connection_declaration.start():]
                if not re.search(r"(?i)(\.Close\s*\(|set\s+.*=\s*Nothing)", remainder):
                    findings.append(Finding(severity="HIGH", category="database", title="Connection cleanup may be missing", description="An ADODB connection appears without cleanup in the supplied block.", file=file_path, line=declaration_line, recommendation="Close the connection and set it to Nothing.", source="static"))

        if re.search(r"(?i)<!--\s*#include\b", code):
            for index, line in enumerate(lines, start=1):
                match = re.search(r"(?i)<!--\s*#include\s+(?:file|virtual)=[\"']([^\"']+)", line)
                if match:
                    include_name = match.group(1)
                    include_path = Path(file_path).parent / include_name
                    if not include_path.exists() and not include_name.lower().startswith(("/", "\\")):
                        findings.append(Finding(severity="HIGH", category="repository-standard", title="Potential missing include file", description=f"Include reference '{include_name}' cannot be resolved from the supplied file location.", file=file_path, line=index, recommendation="Verify the include path and existence.", source="static"))

        return findings

    def _javascript_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        dangerous = (
            (r"\beval\s*\(", "CRITICAL", "Dangerous eval usage", "Code is executed from a dynamic string.", "Remove eval and use explicit logic or a safe parser."),
            (r"\.innerHTML\s*=", "HIGH", "Unsafe DOM HTML assignment", "A value may be inserted into innerHTML.", "Prefer textContent or explicit HTML sanitization."),
            (r"document\.write\s*\(", "HIGH", "Unsafe document.write usage", "Dynamic document output may create XSS risk.", "Use DOM APIs and validated, escaped output."),
        )
        for pattern, severity, title, description, recommendation in dangerous:
            for index, line in enumerate(code.splitlines(), start=1):
                if re.search(pattern, line, re.IGNORECASE):
                    findings.append(Finding(severity=severity, category="security", title=title, description=description, file=file_path, line=index, recommendation=recommendation, source="static"))
                    break
        return findings

    def _xml_findings(self, file_path: str, code: str, language: str) -> list[Finding]:
        findings: list[Finding] = []
        for index, line in enumerate(code.splitlines(), start=1):
            if re.search(r"(?i)(<!DOCTYPE|SYSTEM\s+[\"']https?://|ENTITY\s+)", line):
                findings.append(Finding(severity="CRITICAL", category="security", title="Potential XXE or external XML entity", description="The XML content declares or references a DTD, system identifier, or entity.", file=file_path, line=index, recommendation="Disable DTD/external entity processing and validate the XML input.", source="static"))
                break
            if language == "xsl" and re.search(r"(?i)(document\s*\(|\bvalue-of\b.*select\s*=\s*[\"'][^\"']*\$)", line):
                findings.append(Finding(severity="MEDIUM", category="security", title="Potential dynamic XSLT or XPath expression", description="Dynamic document loading or XPath content should be validated.", file=file_path, line=index, recommendation="Avoid dynamic external document references and escape untrusted XPath values.", source="static"))
                break
        return findings

    def _typescript_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        for index, line in enumerate(code.splitlines(), start=1):
            if re.search(r"\b(eval\s*\(|innerHTML\s*=)", line):
                findings.append(Finding(severity="HIGH", category="security", title="Unsafe dynamic JavaScript operation", description="The code uses eval or innerHTML in a typed JavaScript region.", file=file_path, line=index, recommendation="Use safe typed APIs and DOM text or sanitization.", source="static"))
        return findings

    def _java_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        if re.search(r"(?m)catch\s*\([^)]*Exception[^)]*\)\s*\{\s*\}", code):
            findings.append(Finding(severity="MEDIUM", category="general", title="Empty exception handler", description="An exception handler appears to be empty.", file=file_path, line=1, recommendation="Handle or explicitly log the exception.", source="static"))
        return findings

    def _deduplicate(self, findings: list[Finding]) -> list[Finding]:
        unique: dict[tuple[str, str, str | None, int | None], Finding] = {}
        for finding in findings:
            key = (finding.severity, finding.title, finding.file, finding.line)
            unique.setdefault(key, finding)
        return list(unique.values())
