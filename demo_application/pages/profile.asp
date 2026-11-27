<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/layout.inc"--><!--#include file="../includes/formatting.inc"-->
<%
RequireLogin
Dim displayName
Dim roleName
Dim startedAt
displayName = GetSessionValue("DisplayName")
roleName = GetSessionValue("Role")
startedAt = GetSessionValue("LoggedInAt")
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Profile</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Profile" %><main class="page-shell" id="main-content"><% RenderPageHeading "My profile", "Review current session and account information." %>
<section class="detail-grid"><article class="panel"><h2>Account</h2><dl class="detail-list"><dt>Name</dt><dd><%= HTMLEncode(displayName) %></dd><dt>Role</dt><dd><%= HTMLEncode(roleName) %></dd><dt>User ID</dt><dd><%= HTMLEncode(GetSessionValue("UserId")) %></dd></dl></article><article class="panel"><h2>Session</h2><dl class="detail-list"><dt>Login time</dt><dd><%= FormatDateTimeValue(startedAt) %></dd><dt>Timeout</dt><dd><%= DemoSessionTimeoutMinutes %> minutes</dd><dt>Language</dt><dd><%= HTMLEncode(GetSessionValue("Language")) %></dd></dl></article></section>
</main><% RenderLayoutEnd %></body></html>
<!-- profile page: login requirement -->
<!-- profile page: display name -->
<!-- profile page: role -->
<!-- profile page: user id -->
<!-- profile page: login time -->
<!-- profile page: timeout -->
<!-- profile page: language -->
