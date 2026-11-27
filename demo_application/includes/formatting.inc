<%
Option Explicit

Function FormatCurrency(value)
    If IsNumeric(value) Then
        FormatCurrency = DemoCurrencySymbol & FormatNumber(CDbl(value), 2, -1, 0, -1)
    Else
        FormatCurrency = DemoCurrencySymbol & "0.00"
    End If
End Function

Function FormatDateValue(value)
    If IsDate(value) Then
        FormatDateValue = FormatDateTime(CDate(value), vbShortDate)
    Else
        FormatDateValue = ""
    End If
End Function

Function FormatDateTimeValue(value)
    If IsDate(value) Then
        FormatDateTimeValue = FormatDateTime(CDate(value), vbGeneralDate)
    Else
        FormatDateTimeValue = ""
    End If
End Function

Function FormatStatus(status)
    Dim cssClass
    Select Case LCase(status)
        Case "paid", "closed", "active", "completed"
            cssClass = "status success"
        Case "pending", "processing", "open"
            cssClass = "status warning"
        Case "cancelled", "failed", "inactive"
            cssClass = "status danger"
        Case Else
            cssClass = "status neutral"
    End Select
    FormatStatus = "<span class='" & cssClass & "'>" & HTMLEncode(status) & "</span>"
End Function

Function FormatInitials(displayName)
    Dim parts
    Dim result
    Dim i
    parts = Split(Trim(displayName), " ")
    result = ""
    For i = 0 To UBound(parts)
        If Len(parts(i)) > 0 Then result = result & UCase(Left(parts(i), 1))
    Next
    If Len(result) > 3 Then result = Left(result, 3)
    FormatInitials = result
End Function

Function TruncateText(value, maximumLength)
    If Len(value) <= maximumLength Then
        TruncateText = value
    Else
        TruncateText = Left(value, maximumLength - 3) & "..."
    End If
End Function

Function FormatPercent(value)
    If IsNumeric(value) Then
        FormatPercent = FormatNumber(CDbl(value) * 100, 1) & "%"
    Else
        FormatPercent = "0.0%"
    End If
End Function

Function FormatInteger(value)
    If IsNumeric(value) Then
        FormatInteger = FormatNumber(CLng(value), 0, -1, 0, -1)
    Else
        FormatInteger = "0"
    End If
End Function
%>
<!-- formatting include: currency -->
<!-- formatting include: short date -->
<!-- formatting include: date time -->
<!-- formatting include: status -->
<!-- formatting include: initials -->
<!-- formatting include: truncation -->
<!-- formatting include: percentage -->
<!-- formatting include: integer -->
