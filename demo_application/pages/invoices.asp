<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim searchText
Dim connection
Dim recordset
Dim sqlText
searchText = GetQueryValue("q")
Set connection = OpenDatabase()
Set recordset = CreateRecordset()
If searchText = "" Then
  sqlText = "SELECT TOP 50 * FROM InvoicesView ORDER BY InvoiceDate DESC"
Else
  ' BUG DEMO-103: user input is concatenated directly into the WHERE clause.
  sqlText = "SELECT TOP 50 * FROM InvoicesView WHERE InvoiceNumber LIKE '%" & searchText & "%' OR CustomerName LIKE '%" & searchText & "%' ORDER BY InvoiceDate DESC"
End If
recordset.Open sqlText, connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Invoices</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Invoices" %><main class="page-shell" id="main-content"><% RenderPageHeading "Invoices", "Search invoices and review account balances." %>
<section class="toolbar"><form method="get" class="search-form"><label for="invoice-search">Invoice or customer</label><input id="invoice-search" name="q" value="<%= AttributeEncode(searchText) %>"><button class="primary-button">Search</button></form></section>
<section class="panel"><table class="data-table"><thead><tr><th>Invoice</th><th>Customer</th><th>Date</th><th>Amount</th><th>Status</th></tr></thead><tbody><% Do While Not recordset.EOF %><tr><td><a href="invoice-details.asp?id=<%= recordset("InvoiceId").Value %>"><%= HTMLEncode(recordset("InvoiceNumber").Value) %></a></td><td><%= HTMLEncode(recordset("CustomerName").Value) %></td><td><%= FormatDateValue(recordset("InvoiceDate").Value) %></td><td><%= FormatCurrency(recordset("Amount").Value) %></td><td><%= FormatStatus(recordset("Status").Value) %></td></tr><% recordset.MoveNext: Loop %></tbody></table></section></main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- invoice page: login requirement -->
<!-- invoice page: search input -->
<!-- invoice page: BUG DEMO-103 marker -->
<!-- invoice page: SQL concatenation -->
<!-- invoice page: list rendering -->
<!-- invoice page: status formatting -->
