<%
Option Explicit

Dim DemoConnectionString
Dim DemoAdminRole
Dim DemoAppTitle
Dim DemoPageSize
Dim DemoCurrencySymbol
Dim DemoSessionTimeoutMinutes
Dim DemoLoginPage
Dim DemoDefaultTimezone

DemoConnectionString = "Provider=SQLOLEDB;Server=localhost\SQLEXPRESS;Database=DemoClassicAsp;Trusted_Connection=yes;"
DemoAdminRole = "Administrator"
DemoAppTitle = "Classic ASP Demo"
DemoPageSize = 25
DemoCurrencySymbol = "$"
DemoSessionTimeoutMinutes = 30
DemoLoginPage = "/demo_application/pages/login.asp"
DemoDefaultTimezone = "UTC"

Function IsDebugMode()
    IsDebugMode = False
End Function

Function GetApplicationName()
    GetApplicationName = DemoAppTitle
End Function

Function GetSessionTimeoutMinutes()
    GetSessionTimeoutMinutes = DemoSessionTimeoutMinutes
End Function

Function GetConfiguredPageSize()
    GetConfiguredPageSize = DemoPageSize
End Function

Function ConfigValue(name)
    Select Case LCase(name)
        Case "app_title"
            ConfigValue = DemoAppTitle
        Case "currency"
            ConfigValue = DemoCurrencySymbol
        Case "login_page"
            ConfigValue = DemoLoginPage
        Case "timezone"
            ConfigValue = DemoDefaultTimezone
        Case Else
            ConfigValue = ""
    End Select
End Function
%>
<!-- configuration include: connection -->
<!-- configuration include: application title -->
<!-- configuration include: page size -->
<!-- configuration include: currency -->
<!-- configuration include: session timeout -->
<!-- configuration include: login route -->
<!-- configuration include: timezone -->
<!-- configuration include: debug setting -->
<!-- configuration include: admin role -->
<!-- configuration include: values lookup -->
