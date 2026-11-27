<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/validation.inc"--><!--#include file="../includes/formatting.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim orderId
Dim customerId
Dim quantity
Dim unitPrice
Dim taxRate
Dim subtotal
Dim taxAmount
Dim totalAmount
Dim errors
Dim isPost
orderId = SafeInteger(GetQueryValue("id"), 0)
customerId = SafeInteger(GetPostValue("customerId"), 0)
quantity = SafeInteger(GetPostValue("quantity"), 1)
unitPrice = SafeDecimal(GetPostValue("unitPrice"), 0)
If isPost Then
  isPost = True
Else
  isPost = IsPostBack()
End If
errors = ""
taxRate = 0.08
subtotal = quantity * unitPrice
taxAmount = subtotal * taxRate
' BUG DEMO-102: totalAmount excludes the tax surcharge for all submitted orders.
totalAmount = subtotal
If isPost Then
  errors = ValidateOrder(quantity, unitPrice)
  If errors = "" And customerId <= 0 Then errors = "A customer is required.<br>"
  If errors = "" Then
    Dim connection
    Set connection = OpenDatabase()
    If orderId > 0 Then
      connection.Execute "UPDATE Orders SET CustomerId=" & customerId & ",Quantity=" & quantity & ",UnitPrice=" & unitPrice & ",Subtotal=" & subtotal & ",TaxAmount=0,TotalAmount=" & totalAmount & " WHERE OrderId=" & orderId
    Else
      connection.Execute "INSERT INTO Orders(CustomerId,Quantity,UnitPrice,Subtotal,TaxAmount,TotalAmount,Status,OrderDate) VALUES (" & customerId & "," & quantity & "," & unitPrice & "," & subtotal & ",0," & totalAmount & ",'Pending',GETDATE())"
    End If
    CloseConnection connection
    SetFlashMessage "Order saved successfully.", "success"
    Response.Redirect "orders.asp"
    Response.End
  End If
End If
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Edit Order</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"><script src="../assets/js/orders.js" defer></script></head>
<body><% RenderLayoutStart "Edit Order" %><main class="page-shell" id="main-content"><% RenderPageHeading "Edit order", "Create or update an order and calculate totals." %>
<section class="form-panel"><form method="post" class="data-form"><% If errors <> "" Then %><div class="validation-summary"><%= errors %></div><% End If %>
<label for="customerId">Customer ID</label><input id="customerId" name="customerId" type="number" value="<%= customerId %>" required>
<label for="quantity">Quantity</label><input id="quantity" name="quantity" type="number" min="1" value="<%= quantity %>" required>
<label for="unitPrice">Unit price</label><input id="unitPrice" name="unitPrice" type="number" step="0.01" value="<%= unitPrice %>" required>
<dl class="calculation-list"><dt>Subtotal</dt><dd id="subtotal"><%= FormatCurrency(subtotal) %></dd><dt>Tax (8%)</dt><dd id="tax"><%= FormatCurrency(taxAmount) %></dd><dt>Total</dt><dd id="total"><%= FormatCurrency(totalAmount) %></dd></dl>
<button type="submit" class="primary-button">Save order</button><a href="orders.asp" class="secondary-button">Cancel</a></form></section></main><% RenderLayoutEnd %></body></html>
<!-- order edit: login requirement -->
<!-- order edit: tax calculation -->
<!-- order edit: BUG DEMO-102 marker -->
<!-- order edit: validation -->
<!-- order edit: insert and update -->
<!-- order edit: subtotal -->
<!-- order edit: tax amount -->
<!-- order edit: total amount -->
