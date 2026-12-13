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
        if language in {"js", "html", "htm"}:
            findings.extend(self._javascript_findings(file_path, code))
        if language in {"xml", "xsl"}:
            findings.extend(self._xml_findings(file_path, code, language))
        if language in {"ts", "tsx", "jsx"}:
            findings.extend(self._typescript_findings(file_path, code))
        if language in {"java", "jsp"}:
            findings.extend(self._java_findings(file_path, code))

        return self._deduplicate(findings)

    def _common_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        secret_patterns = (
            r"(?i)(password|pwd|passwd|api[_ -]?key|secret|token|private[_ -]?key|authorization)\s*[=:]\s*[\"'][^\"']+[\"']",
            r"(?i)(connectionstring|dsn)\s*=\s*[\"'][^\"']*(?:password|pwd)\s*=[^\"';]+",
            r"(?i)(?:https?://)[^\s:\/@]+:[^\s@]+@",
        )
        placeholder = re.compile(r"(?i)(example|placeholder|dummy|changeme|replace[_ -]?me|<[^>]+>|xxx+)")
        for index, line in enumerate(code.splitlines(), start=1):
            stripped = line.strip()
            if any(re.search(pattern, stripped) for pattern in secret_patterns):
                if placeholder.search(stripped):
                    continue
                findings.append(Finding(severity="CRITICAL", category="security", title="Hardcoded credential", description="A credential, token, private key, connection secret, or authorization value appears to be hardcoded.", file=file_path, line=index, recommendation="Move the secret to a secure configuration or secret store and rotate exposed credentials.", source="static"))
        return findings

    def _asp_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        lines = code.splitlines()
        findings.extend(self._asp_block_findings(file_path, code))

        joined_code = "\n".join(lines)
        untrusted = self._asp_untrusted_variables(lines)

        parameterized_sql = re.search(
            r"(?is)(CreateParameter|Parameters\.Append|CommandText\s*=\s*[\"'][^\"']*\?|ADODB\.Command)",
            joined_code,
        )
        for index, line in enumerate(lines, start=1):
            sql_sink = re.search(r"(?i)\b(?:SELECT|UPDATE|DELETE|INSERT)\b|\.Execute\s*\(|CommandText|\.Open\s*\(", line)
            if sql_sink and re.search(r"(?is)(\&|\+)", line):
                if self._contains_untrusted_reference(line, untrusted) and not parameterized_sql:
                    findings.append(Finding(severity="CRITICAL", category="security", title="SQL Injection Risk", description="A SQL statement or ADO sink concatenates untrusted ASP request/session data.", file=file_path, line=index, recommendation="Use parameterized ADO Command parameters instead of dynamic SQL concatenation.", source="static"))

        for index, line in enumerate(lines, start=1):
            process_sink = re.search(r"(?i)(WScript\.Shell|Shell\.Application|\.Run\s*\(|\.Exec\s*\(|cmd\.exe|powershell(?:\.exe)?|ProcessStartInfo|Server\.CreateObject)", line)
            if process_sink and self._contains_untrusted_reference(line, untrusted):
                findings.append(Finding(severity="CRITICAL", category="security", title="Command Injection Risk", description="A process or shell API receives untrusted ASP request/session data.", file=file_path, line=index, recommendation="Avoid dynamic shells. Use an allowlist and argument arrays or remove command execution.", source="static"))

        output_sinks = r"(?i)(Response\.Write|Response\.BinaryWrite|innerHTML|document\.write|<%\s*=)"
        sanitizer = r"(?i)(Server\.HTMLEncode|HTMLEncode|HtmlEncode|EncodeForHTML|Replace\s*\(|Validate[A-Za-z]*|Saniti|Escape)"
        for index, line in enumerate(lines, start=1):
            if re.search(output_sinks, line) and self._contains_untrusted_reference(line, untrusted) and not re.search(sanitizer, line):
                findings.append(Finding(severity="HIGH", category="security", title="Potential Reflected XSS", description="Untrusted ASP input reaches an output or HTML sink without a recognized encoding or sanitization call.", file=file_path, line=index, recommendation="HTML-encode output at the sink and validate input before rendering.", source="static"))

        if re.search(r"(?is)(Server\.MapPath|Scripting\.FileSystemObject|\.OpenTextFile|\.CreateTextFile|Include)", joined_code):
            if re.search(r"(?i)(Request|Form|QueryString|Session)", joined_code) or untrusted:
                match = re.search(r"(?i)(Server\.MapPath|Scripting\.FileSystemObject|\.OpenTextFile|\.CreateTextFile|Include)", joined_code)
                line = joined_code[:match.start()].count("\n") + 1 if match else 1
                findings.append(Finding(severity="CRITICAL", category="security", title="Potential Path Traversal", description="A file or include path operation appears to use ASP request/session data.", file=file_path, line=line, recommendation="Canonicalize and constrain paths to an allowlisted base directory; reject traversal sequences.", source="static"))

        for index, line in enumerate(lines, start=1):
            if re.search(r"(?i)(loadXML|Load\s*\(|DOMDocument|XMLDocument|createElement|createTextNode)", line):
                if self._contains_untrusted_reference(line, untrusted) and not re.search(r"(?i)(Server\.HTMLEncode|HTMLEncode|Escape|XMLEncode)", line):
                    findings.append(Finding(severity="HIGH", category="security", title="Potential XML Injection", description="Untrusted ASP values appear in XML loading or document construction without recognized XML escaping.", file=file_path, line=index, recommendation="Use DOM APIs and XML/attribute escaping; validate element and attribute values.", source="static"))

        for index, line in enumerate(lines, start=1):
            stripped = line.strip()
            if re.search(r"(?i)\b(SELECT|UPDATE|DELETE|INSERT)\b.*[\"']\s*&\s*Request\s*\(", " ".join(lines[max(0, index - 3):index + 2]), re.IGNORECASE):
                findings.append(Finding(severity="CRITICAL", category="security", title="SQL Injection Risk", description="SQL text appears to concatenate a Request value.", file=file_path, line=index, recommendation="Use parameterized ADO queries and validate the request value.", source="static"))
                break

            if re.search(r"(?i)\.documentElement\s*\.\s*select(?:Nodes|SingleNode)", stripped):
                guarded = any(re.search(r"(?i)IsObject\s*\(|documentElement\s+Is\s+Nothing|ParseError", context) for context in lines[max(0, index - 5):index])
                if not guarded:
                    findings.append(Finding(severity="CRITICAL", category="validation", title="Unsafe XML dereference", description="XML documentElement is used without sufficient object or ParseError guards.", file=file_path, line=index, recommendation="Guard IsObject(objXML), documentElement Is Nothing, and ParseError before dereferencing.", source="static"))

            if re.search(r"(?i)\bServer\.CreateObject\s*\(", stripped):
                nearby = "\n".join(lines[index - 1:min(len(lines), index + 5)])
                if not re.search(r"(?i)IsObject\s*\(", nearby):
                    findings.append(Finding(severity="HIGH", category="validation", title="COM object validation may be missing", description="A Server.CreateObject call may not be followed by an IsObject check.", file=file_path, line=index, recommendation="Validate the COM object with IsObject and Nothing checks.", source="static"))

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
            (r"\beval\s*\(", "CRITICAL", "Dangerous eval usage", "Code executes a dynamic string.", "Remove eval and use explicit logic or a safe parser."),
            (r"(?:\.innerHTML|\.outerHTML)\s*=", "HIGH", "Unsafe DOM HTML assignment", "A dynamic value may be inserted into HTML.", "Prefer textContent or a proven HTML sanitizer."),
            (r"document\.write(?:ln)?\s*\(", "HIGH", "Unsafe document.write usage", "Dynamic document output may create XSS.", "Use DOM APIs and validated, escaped output."),
            (r"(?:window\.location|document\.location|location\.href|\.src|\.href|\.action)\s*=", "MEDIUM", "Unsafe dynamic URL assignment", "A dynamic URL or DOM target may enable open redirect or script injection.", "Use relative URLs or an allowlist and validate the destination."),
            (r"\.setAttribute\s*\(\s*[\"'](?:href|src|action|on[a-z]+)", "HIGH", "Unsafe dynamic DOM attribute", "A dynamic URL or event attribute may introduce XSS or redirect behavior.", "Validate and encode attribute values; avoid dynamic event handlers."),
            (r"(?:postMessage|dispatchEvent)\s*\(", "MEDIUM", "Dynamic browser message or event dispatch", "Cross-window messages and dynamic events require origin and payload validation.", "Validate event origins and payload types before processing."),
        )
        for pattern, severity, title, description, recommendation in dangerous:
            for index, line in enumerate(code.splitlines(), start=1):
                if re.search(pattern, line, re.IGNORECASE):
                    findings.append(Finding(severity=severity, category="security", title=title, description=description, file=file_path, line=index, recommendation=recommendation, source="static"))
                    break
        return findings

    def _xml_findings(self, file_path: str, code: str, language: str) -> list[Finding]:
        findings: list[Finding] = []
        lines = code.splitlines()
        for index, line in enumerate(lines, start=1):
            if re.search(r"(?i)(<!DOCTYPE|<!ENTITY|SYSTEM\s+[\"']https?://|PUBLIC\s+[\"']|ENTITY\s+)", line):
                findings.append(Finding(severity="CRITICAL", category="security", title="Potential XXE or external XML entity", description="XML declares a DTD, external identifier, or entity that may enable XXE or external resolution.", file=file_path, line=index, recommendation="Disable DTD and external entity resolution; reject or validate external identifiers.", source="static"))
                break

        unsafe_parser_settings = (
            r"(?i)(resolveExternals|setResolveExternals|resolveExternals\s*=\s*(True|1|[\"']yes[\"']))",
            r"(?i)(prohibitDTD|setFeature).*?(False|0)",
            r"(?i)(external-general-entities|external-parameter-entities).*?(true|yes)",
        )
        for index, line in enumerate(lines, start=1):
            if any(re.search(pattern, line) for pattern in unsafe_parser_settings):
                findings.append(Finding(severity="CRITICAL", category="security", title="Unsafe XML parser configuration", description="XML parser settings appear to enable DTD, external entities, or external resolution.", file=file_path, line=index, recommendation="Disable DTDs and external entity resolution and reject untrusted XML safely.", source="static"))

        if language == "xsl":
            for index, line in enumerate(lines, start=1):
                if re.search(r"(?i)(<xsl:include|<xsl:import|document\s*\(|value-of\s+[^>]*select\s*=\s*[\"'][^\"']*\$)", line):
                    findings.append(Finding(severity="MEDIUM", category="security", title="Potential dynamic XSLT or XPath expression", description="Dynamic external XSLT loading or XPath content may require allowlisting and escaping.", file=file_path, line=index, recommendation="Avoid untrusted external documents and validate dynamic XPath/XSLT values.", source="static"))
                    break
        return findings

    def _typescript_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        dangerous = (
            (r"\beval\s*\(", "CRITICAL", "Dangerous eval usage", "Code executes a dynamic string.", "Remove eval and use explicit typed logic."),
            (r"dangerouslySetInnerHTML|\.innerHTML\s*=|\.outerHTML\s*=", "HIGH", "Unsafe React or DOM HTML sink", "Dynamic HTML may allow XSS.", "Avoid dangerouslySetInnerHTML or sanitize with a trusted library."),
            (r"(?:window\.location|location\.href|\.src\s*=|\.href\s*=|\.action\s*=)", "MEDIUM", "Unsafe dynamic URL assignment", "Dynamic URL targets require destination validation.", "Use relative URLs or an allowlist of destination hosts."),
            (r"postMessage\s*\(|dispatchEvent\s*\(", "MEDIUM", "Dynamic browser message or event dispatch", "Origin and payload validation are required.", "Validate event origin and payload before use."),
        )
        for pattern, severity, title, description, recommendation in dangerous:
            for index, line in enumerate(code.splitlines(), start=1):
                if re.search(pattern, line, re.IGNORECASE):
                    findings.append(Finding(severity=severity, category="security", title=title, description=description, file=file_path, line=index, recommendation=recommendation, source="static"))
                    break
        return findings

    def _java_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        if re.search(r"(?m)catch\s*\([^)]*Exception[^)]*\)\s*\{\s*\}", code):
            findings.append(Finding(severity="MEDIUM", category="general", title="Empty exception handler", description="An exception handler appears to be empty.", file=file_path, line=1, recommendation="Handle or explicitly log the exception.", source="static"))
        return findings

    def _deduplicate(self, findings: list[Finding]) -> list[Finding]:
        severity_rank = {"INFO": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
        unique: dict[tuple[str, str | None, int | None], Finding] = {}
        for finding in findings:
            key = (finding.title, finding.file, finding.line)
            existing = unique.get(key)
            if existing is None or severity_rank.get(finding.severity, -1) > severity_rank.get(existing.severity, -1):
                unique[key] = finding
        return list(unique.values())

    def _strip_vbscript_strings_and_comments(self, code: str) -> str:
        cleaned: list[str] = []
        for line in code.splitlines():
            before_comment = line.find("'")
            if before_comment >= 0:
                line = line[:before_comment]
            cleaned.append(re.sub(r'"(?:[^"]|"")*"', '""', line))
        return "\n".join(cleaned)

    def _asp_block_findings(self, file_path: str, code: str) -> list[Finding]:
        findings: list[Finding] = []
        stack: list[tuple[str, int]] = []
        pairs = {
            "if": ("end if", "End If"),
            "for": ("next", "Next"),
            "do": ("loop", "Loop"),
            "while": ("wend", "Wend"),
            "with": ("end with", "End With"),
            "select": ("end select", "End Select"),
            "function": ("end function", "End Function"),
            "sub": ("end sub", "End Sub"),
            "class": ("end class", "End Class"),
        }

        for line_number, line in enumerate(self._strip_vbscript_strings_and_comments(code).splitlines(), start=1):
            stripped = line.strip()
            lower = re.sub(r"\s+", " ", stripped.lower()).strip()
            if not lower:
                continue

            opening = None
            if re.match(r"^if\b.*\bthen\s*$", lower):
                opening = "if"
            elif re.match(r"^for\b", lower):
                opening = "for"
            elif re.match(r"^do(?:\s|$)", lower):
                opening = "do"
            elif re.match(r"^while\b", lower):
                opening = "while"
            elif re.match(r"^with\b", lower):
                opening = "with"
            elif re.match(r"^select\s+case\b", lower):
                opening = "select"
            elif re.match(r"^(?:public\s+|private\s+)?function\b", lower):
                opening = "function"
            elif re.match(r"^(?:public\s+|private\s+)?sub\b", lower):
                opening = "sub"
            elif re.match(r"^(?:public\s+|private\s+)?class\b", lower):
                opening = "class"

            if opening:
                stack.append((opening, line_number))

            closing = None
            if re.match(r"^end\s+if(?:\s|$)", lower):
                closing = "end if"
            elif re.match(r"^next(?:\s|$)", lower):
                closing = "next"
            elif re.match(r"^loop(?:\s|$)", lower):
                closing = "loop"
            elif re.match(r"^wend(?:\s|$)", lower):
                closing = "wend"
            elif re.match(r"^end\s+with(?:\s|$)", lower):
                closing = "end with"
            elif re.match(r"^end\s+select(?:\s|$)", lower):
                closing = "end select"
            elif re.match(r"^end\s+function(?:\s|$)", lower):
                closing = "end function"
            elif re.match(r"^end\s+sub(?:\s|$)", lower):
                closing = "end sub"
            elif re.match(r"^end\s+class(?:\s|$)", lower):
                closing = "end class"

            if closing:
                expected = pairs[stack[-1][0]][0] if stack else ""
                if not stack:
                    findings.append(Finding(severity="CRITICAL", category="syntax", title="Unexpected ASP closing block", description=f"Unexpected '{closing}' has no matching opening block.", file=file_path, line=line_number, recommendation=f"Remove the unmatched '{closing}' block or add the matching opener.", source="static"))
                elif closing != expected:
                    opener, opener_line = stack[-1]
                    required = pairs[opener][1]
                    findings.append(Finding(severity="CRITICAL", category="syntax", title="Mismatched ASP block closure", description=f"Found '{closing}' at line {line_number}, but the open '{opener}' block from line {opener_line} requires '{required}'.", file=file_path, line=line_number, recommendation=f"Use '{required}' as the matching closure.", source="static"))
                else:
                    stack.pop()

        for opener, opener_line in reversed(stack):
            required = pairs[opener][1]
            title = "Missing ASP If closure" if opener == "if" else f"Missing ASP {required} closure"
            findings.append(Finding(severity="CRITICAL", category="syntax", title=title, description=f"The '{opener}' block opened at line {opener_line} has no matching '{required}' closure.", file=file_path, line=opener_line, recommendation=f"Add the matching '{required}' block.", source="static"))
        return findings

    def _asp_untrusted_variables(self, lines: list[str]) -> set[str]:
        sources = re.compile(r"(?i)\b(Request(?:\s*\(.*?\)|\.Form.*|\.QueryString.*|\.Item.*)|QueryString\s*\(|Form\s*\(|Session\s*\()")
        untrusted: set[str] = set()
        for _ in range(len(lines) + 1):
            changed = False
            for line in lines:
                match = re.match(r"(?is)^\s*(?:Dim\s+|Set\s+)?([A-Za-z_]\w*)\s*=\s*(.+)$", line.strip())
                if not match:
                    continue
                name, expression = match.group(1), match.group(2)
                if sources.search(expression) or any(re.search(rf"(?i)\b{re.escape(variable)}\b", expression) for variable in untrusted):
                    if name not in untrusted:
                        untrusted.add(name)
                        changed = True
            if not changed:
                break
        return untrusted

    def _contains_untrusted_reference(self, text: str, untrusted: set[str]) -> bool:
        if re.search(r"(?i)\b(Request(?:\.|\s*\()|Form\s*\(|QueryString\s*\(|Session\s*\()", text):
            return True
        return any(re.search(rf"(?i)\b{re.escape(variable)}\b", text) for variable in untrusted)
