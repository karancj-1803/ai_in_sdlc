<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim customerId
Dim connection
Dim recordset
customerId = SafeInteger(GetQueryValue("id"), 0)
Set connection = OpenDatabase()
Set recordset = CreateRecordset()
recordset.Open "SELECT * FROM Customers WHERE CustomerId=" & customerId, connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Customer Details</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Customer Details" %><main class="page-shell" id="main-content">
<% If recordset.EOF Then %><% RenderEmptyState "Customer not found", "The requested customer does not exist or is no longer available." %><% Else %>
<% RenderPageHeading recordset("CustomerName").Value, "Customer account summary and contact information." %>
<section class="detail-grid"><article class="panel"><h2>Contact</h2><dl class="detail-list"><dt>Email</dt><dd><%= HTMLEncode(recordset("Email").Value) %></dd><dt>Phone</dt><dd><%= HTMLEncode(recordset("Phone").Value) %></dd><dt>Address</dt><dd><%= HTMLEncode(recordset("AddressLine1").Value) %></dd></dl></article><article class="panel"><h2>Account</h2><dl class="detail-list"><dt>Status</dt><dd><%= FormatStatus(recordset("Status").Value) %></dd><dt>Customer ID</dt><dd><%= customerId %></dd></dl></article></section>
<% End If %>
</main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- customer details: login requirement -->
<!-- customer details: identifier validation -->
<!-- customer details: record lookup -->
<!-- customer details: empty state -->
<!-- customer details: contact section -->
<!-- customer details: account section -->
