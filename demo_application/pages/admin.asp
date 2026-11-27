<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/layout.inc"--><!--#include file="../includes/formatting.inc"-->
<%
RequireRole DemoAdminRole
Dim connection
Dim recordset
Set connection = OpenDatabase()
Set recordset = CreateRecordset()
recordset.Open "SELECT TOP 100 * FROM AuditLog ORDER BY LoggedAt DESC", connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Administration</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Administration" %><main class="page-shell" id="main-content"><% RenderPageHeading "Administration", "Administrative settings and audit events." %>
<section class="dashboard-grid"><article class="panel"><h2>Application</h2><dl class="detail-list"><dt>Name</dt><dd><%= HTMLEncode(DemoAppTitle) %></dd><dt>Version</dt><dd>1.0.0</dd><dt>Debug</dt><dd><%= IsDebugMode() %></dd></dl></article><article class="panel"><h2>System health</h2><dl class="detail-list"><dt>Database</dt><dd>Configured</dd><dt>Sessions</dt><dd><%= Application("ActiveSessions") %></dd><dt>Maintenance</dt><dd><%= Application("MaintenanceMode") %></dd></dl></article></section>
<section class="panel"><h2>Audit log</h2><table class="data-table"><thead><tr><th>Time</th><th>Source</th><th>Message</th></tr></thead><tbody><% Do While Not recordset.EOF %><tr><td><%= FormatDateTimeValue(recordset("LoggedAt").Value) %></td><td><%= HTMLEncode(recordset("EventSource").Value) %></td><td><%= HTMLEncode(recordset("EventMessage").Value) %></td></tr><% recordset.MoveNext: Loop %></tbody></table></section>
</main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- admin page: role requirement -->
<!-- admin page: application details -->
<!-- admin page: system health -->
<!-- admin page: audit log -->
