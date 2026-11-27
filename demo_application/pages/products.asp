<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim connection
Dim recordset
Dim category
category = GetQueryValue("category")
Set connection = OpenDatabase()
Set recordset = CreateRecordset()
If category = "" Then recordset.Open "SELECT * FROM ProductsView ORDER BY ProductName", connection, 1, 1 Else recordset.Open "SELECT * FROM ProductsView WHERE Category='" & SqlQuote(category) & "' ORDER BY ProductName", connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Products</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Products" %><main class="page-shell" id="main-content"><% RenderPageHeading "Products", "Browse catalog items and prices." %>
<section class="toolbar"><form method="get" class="search-form"><label for="category">Category</label><select id="category" name="category"><option value="">All</option><option>Accessories</option><option>Office</option><option>Electronics</option></select><button class="primary-button">Filter</button></form><a class="secondary-button" href="product-edit.asp">New product</a></section>
<section class="panel"><table class="data-table"><thead><tr><th>Product</th><th>SKU</th><th>Category</th><th>Price</th><th>Status</th></tr></thead><tbody><% Do While Not recordset.EOF %><tr><td><a href="product-details.asp?id=<%= recordset("ProductId").Value %>"><%= HTMLEncode(recordset("ProductName").Value) %></a></td><td><%= HTMLEncode(recordset("Sku").Value) %></td><td><%= HTMLEncode(recordset("Category").Value) %></td><td><%= FormatCurrency(recordset("UnitPrice").Value) %></td><td><%= FormatStatus(recordset("Status").Value) %></td></tr><% recordset.MoveNext: Loop %></tbody></table></section></main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- products page: login requirement -->
<!-- products page: category filter -->
<!-- products page: record list -->
<!-- products page: product details link -->
<!-- products page: formatting -->
