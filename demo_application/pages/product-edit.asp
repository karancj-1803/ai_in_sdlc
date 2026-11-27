<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/validation.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireRole DemoAdminRole
Dim productId
Dim productName
Dim sku
Dim category
Dim unitPrice
Dim isPost
Dim errors
productId = SafeInteger(GetQueryValue("id"), 0)
productName = GetPostValue("productName")
sku = GetPostValue("sku")
category = GetPostValue("category")
unitPrice = SafeDecimal(GetPostValue("unitPrice"), 0)
isPost = IsPostBack()
errors = ""
If isPost Then
  If Not Required(productName) Then errors = "Product name is required.<br>"
  If Not Required(sku) Then errors = errors & "SKU is required.<br>"
  If Not ValidPositiveDecimal(unitPrice) Then errors = errors & "Price must not be negative.<br>"
  If errors = "" Then
    Dim connection
    Set connection = OpenDatabase()
    If productId > 0 Then
      connection.Execute "UPDATE Products SET ProductName='" & SqlQuote(productName) & "',Sku='" & SqlQuote(sku) & "',Category='" & SqlQuote(category) & "',UnitPrice=" & unitPrice & " WHERE ProductId=" & productId
    Else
      connection.Execute "INSERT INTO Products(ProductName,Sku,Category,UnitPrice,Status) VALUES ('" & SqlQuote(productName) & "','" & SqlQuote(sku) & "','" & SqlQuote(category) & "'," & unitPrice & ",'A')"
    End If
    CloseConnection connection
    SetFlashMessage "Product saved successfully.", "success"
    Response.Redirect "products.asp"
    Response.End
  End If
End If
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Edit Product</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Edit Product" %><main class="page-shell" id="main-content"><% RenderPageHeading "Edit product", "Create or update catalog information." %><section class="form-panel"><form method="post" class="data-form"><% If errors <> "" Then %><div class="validation-summary"><%= errors %></div><% End If %><label for="productName">Product name</label><input id="productName" name="productName" value="<%= AttributeEncode(productName) %>" required><label for="sku">SKU</label><input id="sku" name="sku" value="<%= AttributeEncode(sku) %>" required><label for="category">Category</label><select id="category" name="category"><option>Accessories</option><option>Office</option><option>Electronics</option></select><label for="unitPrice">Unit price</label><input id="unitPrice" name="unitPrice" type="number" step="0.01" value="<%= unitPrice %>" required><button class="primary-button" type="submit">Save product</button><a class="secondary-button" href="products.asp">Cancel</a></form></section></main><% RenderLayoutEnd %></body></html>
<!-- product edit: admin role -->
<!-- product edit: validation -->
<!-- product edit: insert update -->
<!-- product edit: flash message -->
