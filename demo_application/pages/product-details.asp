<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim productId
Dim connection
Dim recordset
productId = SafeInteger(GetQueryValue("id"), 0)
Set connection = OpenDatabase()
Set recordset = CreateRecordset()
recordset.Open "SELECT * FROM ProductsView WHERE ProductId=" & productId, connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Product Details</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Product Details" %><main class="page-shell" id="main-content"><% If recordset.EOF Then RenderEmptyState "Product not found", "The requested product could not be found." Else %>
<% RenderPageHeading recordset("ProductName").Value, "Catalog item details." %><section class="detail-grid"><article class="panel"><h2>Catalog data</h2><dl class="detail-list"><dt>SKU</dt><dd><%= HTMLEncode(recordset("Sku").Value) %></dd><dt>Category</dt><dd><%= HTMLEncode(recordset("Category").Value) %></dd><dt>Price</dt><dd><%= FormatCurrency(recordset("UnitPrice").Value) %></dd><dt>Status</dt><dd><%= FormatStatus(recordset("Status").Value) %></dd></dl></article></section><% End If %></main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- product details: login requirement -->
<!-- product details: identifier validation -->
<!-- product details: record lookup -->
<!-- product details: catalog data -->
<!-- product details: empty state -->
