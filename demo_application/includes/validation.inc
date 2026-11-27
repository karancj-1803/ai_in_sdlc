<%
Option Explicit

Function Required(value)
    Required = (Trim(CStr(value)) <> "")
End Function

Function ValidEmail(value)
    Dim atPosition
    Dim dotPosition
    ValidEmail = False
    atPosition = InStr(value, "@")
    dotPosition = InStrRev(value, ".")
    If atPosition > 1 And dotPosition > atPosition + 1 And dotPosition < Len(value) Then ValidEmail = True
End Function

Function ValidPhone(value)
    Dim i
    Dim character
    ValidPhone = True
    If Len(value) < 7 Then
        ValidPhone = False
    Else
        For i = 1 To Len(value)
            character = Mid(value, i, 1)
            If InStr("0123456789+-() .", character) = 0 Then ValidPhone = False
        Next
    End If
End Function

Function ValidPostalCode(value)
    ValidPostalCode = (Len(value) >= 3 And Len(value) <= 12)
End Function

Function ValidQuantity(value)
    ValidQuantity = False
    If IsNumeric(value) Then
        If CLng(value) > 0 Then ValidQuantity = True
    End If
End Function

Function ValidPositiveDecimal(value)
    ValidPositiveDecimal = False
    If IsNumeric(value) Then
        If CDbl(value) >= 0 Then ValidPositiveDecimal = True
    End If
End Function

Function ValidateCustomer(name, email, phone, postalCode)
    Dim errors
    errors = ""
    If Not Required(name) Then errors = errors & "Customer name is required.<br>"
    If Not ValidEmail(email) Then errors = errors & "A valid email address is required.<br>"
    If Not ValidPhone(phone) Then errors = errors & "A valid phone number is required.<br>"
    If Not ValidPostalCode(postalCode) Then errors = errors & "A valid postal code is required.<br>"
    ValidateCustomer = errors
End Function

Function ValidateLogin(username, password)
    Dim errors
    errors = ""
    If Not Required(username) Then errors = errors & "Username is required.<br>"
    If Len(password) < 8 Then errors = errors & "Password must contain at least eight characters.<br>"
    ValidateLogin = errors
End Function

Function ValidateOrder(quantity, unitPrice)
    Dim errors
    errors = ""
    If Not ValidQuantity(quantity) Then errors = errors & "Quantity must be greater than zero.<br>"
    If Not ValidPositiveDecimal(unitPrice) Then errors = errors & "Unit price must not be negative.<br>"
    ValidateOrder = errors
End Function

Function ValidateSupportTicket(title, description)
    Dim errors
    errors = ""
    If Len(title) < 5 Then errors = errors & "Title must contain at least five characters.<br>"
    If Len(description) < 20 Then errors = errors & "Description must contain at least twenty characters.<br>"
    ValidateSupportTicket = errors
End Function
%>
<!-- validation include: required field -->
<!-- validation include: email -->
<!-- validation include: phone -->
<!-- validation include: postal code -->
<!-- validation include: quantity -->
<!-- validation include: decimal -->
<!-- validation include: customer -->
<!-- validation include: login -->
<!-- validation include: order -->
<!-- validation include: support ticket -->
