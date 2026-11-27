<%
Option Explicit

Function GetSessionValue(name)
    If IsEmpty(Session(name)) Then
        GetSessionValue = ""
    Else
        GetSessionValue = CStr(Session(name))
    End If
End Function

Function IsLoggedIn()
    IsLoggedIn = (SafeInteger(GetSessionValue("UserId"), 0) > 0)
End Function

Function RequireLogin()
    If Not IsLoggedIn() Then
        Response.Redirect DemoLoginPage & "?return=" & Server.UrlEncode(Request.ServerVariables("SCRIPT_NAME"))
        Response.End
    End If
End Function

Function HasRole(roleName)
    Dim role
    role = LCase(GetSessionValue("Role"))
    HasRole = (role = LCase(roleName))
End Function

Function RequireRole(roleName)
    If Not IsLoggedIn() Then
        RequireLogin
    ElseIf Not HasRole(roleName) Then
        Response.Status = "403 Forbidden"
        Response.Redirect "pages/error.asp?code=403"
        Response.End
    End If
End Function

Sub SetAuthenticatedUser(userId, displayName, roleName)
    Session("UserId") = userId
    Session("DisplayName") = displayName
    Session("Role") = roleName
    Session("LoggedInAt") = Now
End Sub

Sub ClearAuthenticatedUser()
    Session("UserId") = 0
    Session("DisplayName") = ""
    Session("Role") = "Guest"
    Session("LoggedInAt") = Empty
End Sub

Function HTMLEncode(value)
    Dim text
    text = CStr(value)
    text = Replace(text, "&", "&amp;")
    text = Replace(text, "<", "&lt;")
    text = Replace(text, ">", "&gt;")
    text = Replace(text, Chr(34), "&quot;")
    text = Replace(text, "'", "&#39;")
    HTMLEncode = text
End Function

Function AttributeEncode(value)
    AttributeEncode = HTMLEncode(value)
End Function

Function IsPostBack()
    IsPostBack = (UCase(Request.ServerVariables("REQUEST_METHOD")) = "POST")
End Function

Function GetPostValue(name)
    GetPostValue = Trim(Request.Form(name))
End Function

Function GetQueryValue(name)
    GetQueryValue = Trim(Request.QueryString(name))
End Function

Sub SetFlashMessage(message, level)
    Session("FlashMessage") = message
    Session("FlashLevel") = level
End Sub

Function ConsumeFlashMessage()
    ConsumeFlashMessage = GetSessionValue("FlashMessage")
    Session("FlashMessage") = ""
    Session("FlashLevel") = ""
End Function
%>
<!-- session include: session lookup -->
<!-- session include: login check -->
<!-- session include: login redirect -->
<!-- session include: role check -->
<!-- session include: role redirect -->
<!-- session include: set authentication -->
<!-- session include: clear authentication -->
<!-- session include: html encoding -->
<!-- session include: attribute encoding -->
<!-- session include: post detection -->
<!-- session include: post lookup -->
<!-- session include: query lookup -->
<!-- session include: flash message -->
