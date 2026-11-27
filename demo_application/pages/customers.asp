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
  sqlText = "SELECT TOP 25 CustomerId, CustomerName, Email, Phone, City, Status FROM Customers ORDER BY CustomerName"
Else
  sqlText = "SELECT TOP 25 CustomerId, CustomerName, Email, Phone, City, Status FROM Customers WHERE CustomerName LIKE '%" & SqlQuote(searchText) & "%' ORDER BY CustomerName"
End If
recordset.Open sqlText, connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Customers</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"><script src="../assets/js/tables.js" defer></script></head>
<body><% RenderLayoutStart "Customers" %><main class="page-shell" id="main-content">
<% RenderPageHeading "Customers", "Browse and maintain customer accounts." %>
<section class="toolbar"><form method="get" class="search-form"><label for="customer-search">Search customers</label><input id="customer-search" name="q" value="<%= AttributeEncode(searchText) %>"><button class="primary-button">Search</button></form><a class="secondary-button" href="customer-edit.asp">New customer</a></section>
<section class="panel"><table class="data-table sortable-table"><thead><tr><th>Customer</th><th>Email</th><th>Phone</th><th>City</th><th>Status</th><th>Actions</th></tr></thead><tbody>
<% Do While Not recordset.EOF %><tr><td><a href="customer-details.asp?id=<%= recordset("CustomerId").Value %>"><%= HTMLEncode(recordset("CustomerName").Value) %></a></td><td><%= HTMLEncode(recordset("Email").Value) %></td><td><%= HTMLEncode(recordset("Phone").Value) %></td><td><%= HTMLEncode(recordset("City").Value) %></td><td><%= FormatStatus(recordset("Status").Value) %></td><td><a href="customer-edit.asp?id=<%= recordset("CustomerId").Value %>">Edit</a></td></tr><% recordset.MoveNext: Loop %>
</tbody></table></section>
</main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- customer page: login requirement -->
<!-- customer page: search -->
<!-- customer page: parameter escaping -->
<!-- customer page: list rendering -->
<!-- customer page: status formatting -->
<!-- customer page: edit link -->
<!-- customer page: details link -->
<!-- customer page: toolbar -->
<!-- customer page: accessibility -->
