<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim connection
Dim recordset
Dim productId
Dim quantity
Dim isPost
Dim errors
isPost = IsPostBack()
productId = SafeInteger(GetPostValue("productId"), 0)
quantity = SafeInteger(GetPostValue("quantity"), 0)
errors = ""
If isPost Then
  If productId <= 0 Or quantity <= 0 Then
    errors = "Product and quantity are required."
  Else
    Set connection = OpenDatabase()
    ' BUG DEMO-104: read then update is not atomic and can oversell concurrent reservations.
    recordset = ""
    Dim available
    available = ExecuteScalar("SELECT AvailableQuantity FROM Inventory WHERE ProductId=" & productId)
    If available >= quantity Then
      ExecuteNonQuery "UPDATE Inventory SET AvailableQuantity=AvailableQuantity-" & quantity & " WHERE ProductId=" & productId
      SetFlashMessage "Inventory reservation created.", "success"
    Else
      errors = "Insufficient inventory for reservation."
    End If
    CloseConnection connection
  End If
End If
Set connection = OpenDatabase()
Set recordset = CreateRecordset()
recordset.Open "SELECT * FROM InventoryView ORDER BY ProductName", connection, 1, 1
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Inventory</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Inventory" %><main class="page-shell" id="main-content"><% RenderPageHeading "Inventory", "Review and reserve available stock." %>
<% If errors <> "" Then %><div class="validation-summary"><%= HTMLEncode(errors) %></div><% End If %>
<section class="form-panel"><form method="post" class="data-form"><label for="productId">Product ID</label><input id="productId" name="productId" type="number" required><label for="quantity">Quantity</label><input id="quantity" name="quantity" type="number" min="1" required><button class="primary-button">Reserve inventory</button></form></section>
<section class="panel"><table class="data-table"><thead><tr><th>Product</th><th>Available</th><th>Reserved</th><th>Reorder point</th></tr></thead><tbody><% Do While Not recordset.EOF %><tr><td><%= HTMLEncode(recordset("ProductName").Value) %></td><td><%= recordset("AvailableQuantity").Value %></td><td><%= recordset("ReservedQuantity").Value %></td><td><%= recordset("ReorderPoint").Value %></td></tr><% recordset.MoveNext: Loop %></tbody></table></section></main><% RenderLayoutEnd %></body></html>
<% CloseRecordset recordset: CloseConnection connection %>
<!-- inventory page: login requirement -->
<!-- inventory page: reservation form -->
<!-- inventory page: availability lookup -->
<!-- inventory page: BUG DEMO-104 marker -->
<!-- inventory page: non-atomic update -->
<!-- inventory page: inventory list -->
