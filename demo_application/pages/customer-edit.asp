<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/validation.inc"--><!--#include file="../includes/layout.inc"-->
<%
RequireLogin
Dim customerId
Dim name
Dim email
Dim phone
Dim postalCode
Dim errors
Dim isPost
customerId = SafeInteger(GetQueryValue("id"), 0)
name = GetPostValue("name")
email = GetPostValue("email")
phone = GetPostValue("phone")
postalCode = GetPostValue("postalCode")
isPost = IsPostBack()
If isPost Then
  errors = ValidateCustomer(name, email, phone, postalCode)
  If errors = "" Then
    Dim connection
    Set connection = OpenDatabase()
    If customerId > 0 Then
      connection.Execute "UPDATE Customers SET CustomerName='" & SqlQuote(name) & "',Email='" & SqlQuote(email) & "',Phone='" & SqlQuote(phone) & "',PostalCode='" & SqlQuote(postalCode) & "' WHERE CustomerId=" & customerId
    Else
      connection.Execute "INSERT INTO Customers(CustomerName,Email,Phone,PostalCode,Status) VALUES ('" & SqlQuote(name) & "','" & SqlQuote(email) & "','" & SqlQuote(phone) & "','" & SqlQuote(postalCode) & "','A')"
    End If
    CloseConnection connection
    SetFlashMessage "Customer saved successfully.", "success"
    Response.Redirect "customers.asp"
    Response.End
  End If
End If
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Edit Customer</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Edit Customer" %><main class="page-shell" id="main-content"><% RenderPageHeading "Edit customer", "Create or update customer contact data." %>
<section class="form-panel"><form method="post" class="data-form"><% If errors <> "" Then %><div class="validation-summary"><%= errors %></div><% End If %>
<label for="name">Customer name</label><input id="name" name="name" value="<%= AttributeEncode(name) %>" required>
<label for="email">Email</label><input id="email" name="email" type="email" value="<%= AttributeEncode(email) %>" required>
<label for="phone">Phone</label><input id="phone" name="phone" value="<%= AttributeEncode(phone) %>">
<label for="postalCode">Postal code</label><input id="postalCode" name="postalCode" value="<%= AttributeEncode(postalCode) %>">
<button type="submit" class="primary-button">Save customer</button><a href="customers.asp" class="secondary-button">Cancel</a></form></section></main><% RenderLayoutEnd %></body></html>
<!-- customer edit: login requirement -->
<!-- customer edit: postback detection -->
<!-- customer edit: field validation -->
<!-- customer edit: insert update split -->
<!-- customer edit: parameter escaping -->
<!-- customer edit: flash message -->
<!-- customer edit: redirect -->
