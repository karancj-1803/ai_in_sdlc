<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim orderId
Dim connection
Dim orderRecord
Dim lineRecord
orderId = SafeInteger(GetQueryValue("id"), 0)
Set connection = OpenDatabase()
Set orderRecord = CreateRecordset()
Set lineRecord = CreateRecordset()
orderRecord.Open "SELECT * FROM OrdersView WHERE OrderId=" & orderId, connection, 1, 1
lineRecord.Open "SELECT * FROM OrderLinesView WHERE OrderId=" & orderId, connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Order Details</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Order Details" %><main class="page-shell" id="main-content"><% If orderRecord.EOF Then RenderEmptyState "Order not found", "The requested order could not be found." Else %>
<% RenderPageHeading "Order #" & orderId, "Review order information and line items." %><section class="detail-grid"><article class="panel"><h2>Summary</h2><dl class="detail-list"><dt>Customer</dt><dd><%= HTMLEncode(orderRecord("CustomerName").Value) %></dd><dt>Date</dt><dd><%= FormatDateValue(orderRecord("OrderDate").Value) %></dd><dt>Status</dt><dd><%= FormatStatus(orderRecord("Status").Value) %></dd></dl></article></section>
<section class="panel"><h2>Line items</h2><table class="data-table"><thead><tr><th>Product</th><th>Quantity</th><th>Unit price</th><th>Line total</th></tr></thead><tbody><% Do While Not lineRecord.EOF %><tr><td><%= HTMLEncode(lineRecord("ProductName").Value) %></td><td><%= lineRecord("Quantity").Value %></td><td><%= FormatCurrency(lineRecord("UnitPrice").Value) %></td><td><%= FormatCurrency(lineRecord("Quantity").Value * lineRecord("UnitPrice").Value) %></td></tr><% lineRecord.MoveNext: Loop %></tbody></table></section>
<% End If %></main><% RenderLayoutEnd %></body></html>
<% CloseRecordset lineRecord: CloseRecordset orderRecord: CloseConnection connection %>
<!-- order details: login requirement -->
<!-- order details: identifier validation -->
<!-- order details: order record -->
<!-- order details: line records -->
<!-- order details: summary -->
<!-- order details: status -->
<!-- order details: totals -->
