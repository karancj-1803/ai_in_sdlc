<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim reportType
reportType = GetQueryValue("report")
If reportType = "" Then reportType = "sales"
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Reports</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"><script src="../assets/js/charts.js" defer></script></head>
<body><% RenderLayoutStart "Reports" %><main class="page-shell" id="main-content"><% RenderPageHeading "Reports", "View operational summaries and downloadable metrics." %>
<section class="toolbar"><nav class="tab-list"><a href="reports.asp?report=sales">Sales</a><a href="reports.asp?report=inventory">Inventory</a><a href="reports.asp?report=customers">Customers</a><a href="reports.asp?report=invoices">Invoices</a></nav></section>
<section class="dashboard-grid"><article class="panel"><h2><%= HTMLEncode(reportType) %> summary</h2><div class="report-chart" data-report="<%= HTMLEncode(reportType) %>" aria-label="<%= HTMLEncode(reportType) %> chart"><div class="bar" style="height:58%"></div><div class="bar" style="height:72%"></div><div class="bar" style="height:45%"></div><div class="bar" style="height:84%"></div><div class="bar" style="height:67%"></div></div></article><article class="panel"><h2>Report details</h2><dl class="detail-list"><dt>Current report</dt><dd><%= HTMLEncode(reportType) %></dd><dt>Period</dt><dd>Last 30 days</dd><dt>Source</dt><dd>Demo database</dd></dl></article></section>
</main><% RenderLayoutEnd %></body></html>
<!-- reports page: sales report -->
<!-- reports page: inventory report -->
<!-- reports page: customer report -->
<!-- reports page: invoice report -->
<!-- reports page: chart -->
<!-- reports page: date period -->
<!-- reports page: export marker -->
