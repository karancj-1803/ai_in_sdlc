<%@ Language=VBScript %><% Option Explicit %>
<!--#include file="../includes/config.inc"--><!--#include file="../includes/database.inc"--><!--#include file="../includes/session.inc"--><!--#include file="../includes/validation.inc"--><!--#include file="../includes/layout.inc"--><!--#include file="../includes/formatting.inc"-->
<%
RequireLogin
Dim titleText
Dim descriptionText
Dim errors
Dim isPost
isPost = IsPostBack()
titleText = GetPostValue("title")
descriptionText = GetPostValue("description")
errors = ""
If isPost Then
  errors = ValidateSupportTicket(titleText, descriptionText)
  If errors = "" Then
    Dim connection
    Set connection = OpenDatabase()
    connection.Execute "INSERT INTO SupportTickets(Title,Description,Status,CreatedAt,CreatedBy) VALUES ('" & SqlQuote(titleText) & "','" & SqlQuote(descriptionText) & "','Open',GETDATE()," & SafeInteger(GetSessionValue("UserId"), 0) & ")"
    CloseConnection connection
    SetFlashMessage "Support ticket submitted.", "success"
  End If
End If
%>
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Support</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="../assets/css/site.css"></head>
<body><% RenderLayoutStart "Support" %><main class="page-shell" id="main-content"><% RenderPageHeading "Support", "Submit an application support request." %>
<% RenderFlashMessage %><section class="form-panel"><form method="post" class="data-form"><% If errors <> "" Then %><div class="validation-summary"><%= errors %></div><% End If %><label for="title">Title</label><input id="title" name="title" value="<%= AttributeEncode(titleText) %>" required><label for="description">Description</label><textarea id="description" name="description" rows="8" required><%= HTMLEncode(descriptionText) %></textarea><button class="primary-button" type="submit">Submit ticket</button></form></section></main><% RenderLayoutEnd %></body></html>
<!-- support page: login requirement -->
<!-- support page: title -->
<!-- support page: description -->
<!-- support page: validation -->
<!-- support page: insert -->
<!-- support page: flash message -->
