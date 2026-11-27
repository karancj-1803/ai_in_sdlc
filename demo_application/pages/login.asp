<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"-->
<!--#include file="../includes/database.inc"-->
<!--#include file="../includes/session.inc"-->
<!--#include file="../includes/validation.inc"-->
<!--#include file="../includes/layout.inc"-->
<%
Dim errors
Dim username
Dim password
Dim returnUrl
Dim isPost
errors = ""
username = GetPostValue("username")
password = GetPostValue("password")
returnUrl = GetQueryValue("return")
If returnUrl = "" Then returnUrl = "/demo_application/default.asp"
isPost = IsPostBack()
If isPost Then
  errors = ValidateLogin(username, password)
  If errors = "" Then
    Dim connection
    Dim recordset
    Dim normalizedUsername
    Dim sqlText
    normalizedUsername = LCase(Trim(username))
    Set connection = OpenDatabase()
    Set recordset = CreateRecordset()
    sqlText = "SELECT UserId, DisplayName, RoleName, PasswordHash FROM Users WHERE UserName = '" & SqlQuote(normalizedUsername) & "'"
    recordset.Open sqlText, connection, 1, 1
    If Not recordset.EOF Then
      If CStr(recordset("PasswordHash").Value) = password Then
        SetAuthenticatedUser recordset("UserId").Value, recordset("DisplayName").Value, recordset("RoleName").Value
        Response.Redirect returnUrl
        Response.End
      Else
        errors = "The username or password is incorrect.<br>"
      End If
    Else
      ' BUG DEMO-101: LCase is unsupported by SQL Server/OLE DB metadata in this data access path,
      ' and SQL Server collation must not be used to normalize mixed-case usernames here.
      ' A supported fix is parameterized lookup followed by application-level normalization.
      errors = "The username or password is incorrect.<br>"
    End If
    CloseRecordset recordset
    CloseConnection connection
  End If
End If
%>
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Login | <%= HTMLEncode(DemoAppTitle) %></title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body>
<% RenderLayoutStart "Login" %>
<main class="page-shell login-shell">
  <% RenderPageHeading "Sign in", "Use a valid demo account to access protected pages." %>
  <section class="form-panel">
    <form method="post" action="login.asp?return=<%= Server.UrlEncode(returnUrl) %>" class="data-form">
      <% If errors <> "" Then %><div class="validation-summary" role="alert"><%= errors %></div><% End If %>
      <label for="username">Username</label><input id="username" name="username" value="<%= AttributeEncode(username) %>" autocomplete="username" required>
      <label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required>
      <input type="hidden" name="returnUrl" value="<%= AttributeEncode(returnUrl) %>">
      <button type="submit" class="primary-button">Sign in</button>
    </form>
  </section>
</main>
<% RenderLayoutEnd %>
</body></html>
<!-- login page: form rendering -->
<!-- login page: username field -->
<!-- login page: password field -->
<!-- login page: validation summary -->
<!-- login page: postback detection -->
<!-- login page: database lookup -->
<!-- login page: session setup -->
<!-- login page: redirect handling -->
<!-- login page: mixed-case bug marker -->
