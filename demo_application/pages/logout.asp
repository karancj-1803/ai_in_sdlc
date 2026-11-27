<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"-->
<!--#include file="../includes/database.inc"-->
<!--#include file="../includes/session.inc"-->
<!--#include file="../includes/layout.inc"-->
<%
If IsLoggedIn() Then
  ClearAuthenticatedUser
  Session.Abandon()
End If
Response.Redirect "/demo_application/pages/login.asp"
%>
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Logout</title><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body>
<p>Ending your session.</p>
</body>
</html>
<!-- logout page: authentication check -->
<!-- logout page: session clear -->
<!-- logout page: session abandon -->
<!-- logout page: redirect -->
<!-- logout page: audit marker -->
<!-- logout page: cookie marker -->
<!-- logout page: cache marker -->
