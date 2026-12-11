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


def test_parameterized_query_is_not_reported_as_sql_injection():
    code = '''
Set objCmd = Server.CreateObject("ADODB.Command")
objCmd.CommandText = "SELECT * FROM USERS WHERE ID=?"
Set objParam = objCmd.CreateParameter("ID", 3, 1, 10, Request("ID"))
'''
    findings = StaticAnalyzer().analyze("pages/user.asp", code)

    assert not any(f.title == "SQL Injection Risk" for f in findings)


def test_reflected_xss_is_critical_for_untrusted_output():
    code = 'Response.Write Request.QueryString("name")'
    findings = StaticAnalyzer().analyze("pages/profile.asp", code)

    assert any(f.title == "Potential Reflected XSS" for f in findings)


def test_command_injection_is_critical():
    code = 'Set shell = Server.CreateObject("WScript.Shell")\nshell.Run "cmd.exe /c " & Request("command")'
    findings = StaticAnalyzer().analyze("pages/admin.asp", code)

    assert any(f.title == "Command Injection Risk" for f in findings)


def test_path_traversal_is_critical():
    code = 'Set file = Server.CreateObject("Scripting.FileSystemObject")\npath = Server.MapPath(Request("file"))'
    findings = StaticAnalyzer().analyze("pages/download.asp", code)

    assert any(f.title == "Potential Path Traversal" for f in findings)


def test_html_javascript_sink_is_detected():
    code = '<div></div><script>document.write(location.search)</script>'
    findings = StaticAnalyzer().analyze("pages/view.html", code)

    assert any(f.title == "Unsafe document.write usage" for f in findings)


def test_mismatched_asp_closing_block_is_critical():
    code = 'If Request("ok") = "yes" Then\n  For Each item In items\nEnd If'
    findings = StaticAnalyzer().analyze("pages/test.asp", code)

    assert any(f.title == "Mismatched ASP block closure" for f in findings)


def test_reflected_xss_variable_is_detected_across_assignment():
    code = 'name = Request.QueryString("name")\nResponse.Write name'
    findings = StaticAnalyzer().analyze("pages/profile.asp", code)

    assert any(f.title == "Potential Reflected XSS" for f in findings)


def test_escaped_reflected_output_is_not_reported():
    code = 'name = Request.QueryString("name")\nResponse.Write Server.HtmlEncode(name)'
    findings = StaticAnalyzer().analyze("pages/profile.asp", code)

    assert not any(f.title == "Potential Reflected XSS" for f in findings)


def test_react_dangerously_set_inner_html_is_high():
    code = '<div dangerouslySetInnerHTML={{ __html: value }} />'
    findings = StaticAnalyzer().analyze("src/Profile.tsx", code)

    assert any(f.title == "Unsafe React or DOM HTML sink" for f in findings)


def test_xml_external_parser_setting_is_critical():
    code = 'objXML.resolveExternals = True'
    findings = StaticAnalyzer().analyze("config/load.xml", code)

    assert any(f.title == "Unsafe XML parser configuration" for f in findings)
