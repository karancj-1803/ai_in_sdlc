<%
Option Explicit

Function OpenDatabase()
    Dim connection
    Set connection = Server.CreateObject("ADODB.Connection")
    connection.CommandTimeout = 30
    connection.ConnectionTimeout = 15
    connection.Open DemoConnectionString
    Set OpenDatabase = connection
End Function

Function CreateRecordset()
    Set CreateRecordset = Server.CreateObject("ADODB.Recordset")
End Function

Sub CloseRecordset(ByRef recordset)
    If IsObject(recordset) Then
        If recordset.State <> 0 Then recordset.Close
        Set recordset = Nothing
    End If
End Sub

Sub CloseConnection(ByRef connection)
    If IsObject(connection) Then
        If connection.State <> 0 Then connection.Close
        Set connection = Nothing
    End If
End Sub

Function SqlQuote(value)
    SqlQuote = Replace(CStr(value), "'", "''")
End Function

Function SqlDate(value)
    If IsDate(value) Then
        SqlDate = "'" & Year(value) & "-" & Right("0" & Month(value), 2) & "-" & Right("0" & Day(value), 2) & "'"
    Else
        SqlDate = "NULL"
    End If
End Function

Function SafeInteger(value, defaultValue)
    If IsNumeric(value) Then
        SafeInteger = CLng(value)
    Else
        SafeInteger = defaultValue
    End If
End Function

Function SafeDecimal(value, defaultValue)
    If IsNumeric(value) Then
        SafeDecimal = CDbl(value)
    Else
        SafeDecimal = CDbl(defaultValue)
    End If
End Function

Function ExecuteScalar(sqlText)
    Dim connection
    Dim recordset
    ExecuteScalar = Empty
    Set connection = OpenDatabase()
    Set recordset = connection.Execute(sqlText)
    If Not recordset.EOF Then ExecuteScalar = recordset.Fields(0).Value
    CloseRecordset recordset
    CloseConnection connection
End Function

Function ExecuteNonQuery(sqlText)
    Dim connection
    Dim rowsAffected
    rowsAffected = 0
    Set connection = OpenDatabase()
    connection.Execute sqlText, rowsAffected
    ExecuteNonQuery = rowsAffected
    CloseConnection connection
End Function

Sub LogDatabaseError(ByVal sourceName, ByVal errorText)
    Dim connection
    Dim safeSource
    Dim safeError
    safeSource = Replace(sourceName, "'", "''")
    safeError = Replace(errorText, "'", "''")
    If Len(safeError) > 1000 Then safeError = Left(safeError, 1000)
    On Error Resume Next
    Set connection = OpenDatabase()
    connection.Execute "INSERT INTO AuditLog(EventSource, EventMessage, LoggedAt) VALUES ('" & safeSource & "','" & safeError & "',GETDATE())"
    CloseConnection connection
    On Error GoTo 0
End Sub
%>
<!-- database include: connection -->
<!-- database include: recordset -->
<!-- database include: cleanup -->
<!-- database include: quoting -->
<!-- database include: date formatting -->
<!-- database include: integer conversion -->
<!-- database include: decimal conversion -->
<!-- database include: scalar query -->
<!-- database include: non-query execution -->
<!-- database include: error logging -->
