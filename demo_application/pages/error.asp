<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/layout.inc"-->
<%
Dim errorCode
Dim errorTitle
Dim errorDetail
errorCode = GetQueryValue("code")
If errorCode = "" Then errorCode = "500"
Select Case errorCode
  Case "403"
    errorTitle = "Access denied"
    errorDetail = "Your account does not have permission to view this page."
  Case "404"
    errorTitle = "Page not found"
    errorDetail = "The requested page could not be found."
  Case Else
    errorTitle = "Unexpected error"
    errorDetail = "The request could not be completed. Please try again later."
End Select
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title><%= HTMLEncode(errorTitle) %></title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart errorTitle %><main class="page-shell error-shell" id="main-content"><section class="empty-state" role="alert"><p class="eyebrow">Error <%= HTMLEncode(errorCode) %></p><h1><%= HTMLEncode(errorTitle) %></h1><p><%= HTMLEncode(errorDetail) %></p><a class="primary-button" href="/demo_application/default.asp">Return to dashboard</a></section></main><% RenderLayoutEnd %></body></html>
<!-- error page: status code -->
<!-- error page: access denied -->
<!-- error page: page not found -->
<!-- error page: unexpected error -->
<!-- error page: safe detail -->
<!-- error page: dashboard link -->
