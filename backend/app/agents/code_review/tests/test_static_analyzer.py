from code_review_agent.analyzers.static_analyzer import StaticAnalyzer


def test_sql_injection_is_critical():
    code = 'sql = "SELECT * FROM USERS WHERE ID=" & Request("ID")\nSet objRS = objConn.Execute(sql)'
    findings = StaticAnalyzer().analyze("pages/user.asp", code)

    assert any(f.title == "SQL Injection Risk" for f in findings)
    assert any(f.severity == "CRITICAL" for f in findings)


def test_missing_asp_end_if_is_critical():
    code = 'If Request("ID") <> "" Then\n  Response.Write "Found"'
    findings = StaticAnalyzer().analyze("pages/user.asp", code)

    assert any("Missing ASP If closure" == f.title for f in findings)


def test_javascript_inner_html_is_high():
    code = 'element.innerHTML = untrustedValue;'
    findings = StaticAnalyzer().analyze("scripts/app.js", code)

    assert any(f.title == "Unsafe DOM HTML assignment" for f in findings)


def test_xml_external_entity_is_critical():
    code = '<!DOCTYPE root SYSTEM "http://example.com/root.dtd">'
    findings = StaticAnalyzer().analyze("config/data.xml", code)

    assert any(f.title == "Potential XXE or external XML entity" for f in findings)
