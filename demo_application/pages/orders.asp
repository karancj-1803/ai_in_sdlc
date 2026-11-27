<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim connection
Dim recordset
Dim statusFilter
statusFilter = GetQueryValue("status")
Set connection = OpenDatabase()
Set recordset = CreateRecordset()
If statusFilter = "" Then
  recordset.Open "SELECT TOP 50 * FROM OrdersView ORDER BY OrderDate DESC", connection, 1, 1
Else
  recordset.Open "SELECT TOP 50 * FROM OrdersView WHERE Status='" & SqlQuote(statusFilter) & "' ORDER BY OrderDate DESC", connection, 1, 1
End If
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Orders</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Orders" %><main class="page-shell" id="main-content"><% RenderPageHeading "Orders", "Review and manage customer orders." %>
<section class="toolbar"><form method="get" class="search-form"><label for="statusFilter">Status</label><select id="statusFilter" name="status"><option value="">All</option><option value="Pending">Pending</option><option value="Processing">Processing</option><option value="Paid">Paid</option><option value="Shipped">Shipped</option></select><button class="primary-button">Filter</button></form><a class="secondary-button" href="order-edit.asp">New order</a></section>
<section class="panel"><table class="data-table"><thead><tr><th>Order</th><th>Customer</th><th>Date</th><th>Status</th><th>Total</th><th>Actions</th></tr></thead><tbody>
<% Do While Not recordset.EOF %><tr><td><a href="order-details.asp?id=<%= recordset("OrderId").Value %>">#<%= recordset("OrderId").Value %></a></td><td><%= HTMLEncode(recordset("CustomerName").Value) %></td><td><%= FormatDateValue(recordset("OrderDate").Value) %></td><td><%= FormatStatus(recordset("Status").Value) %></td><td><%= FormatCurrency(recordset("TotalAmount").Value) %></td><td><a href="order-edit.asp?id=<%= recordset("OrderId").Value %>">Edit</a></td></tr><% recordset.MoveNext: Loop %>
</tbody></table></section></main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- orders page: login requirement -->
<!-- orders page: status filter -->
<!-- orders page: query escaping -->
<!-- orders page: order list -->
<!-- orders page: date formatting -->
<!-- orders page: currency formatting -->
<!-- orders page: actions -->
