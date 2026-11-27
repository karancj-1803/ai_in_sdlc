# DEMO-103: Invoice search is vulnerable to SQL injection

## Issue type
Security bug

## Priority
Critical

## Environment
- Windows Server IIS
- Classic ASP
- SQL Server Express
- Chrome and Edge

## Summary
Invoice search concatenates user input directly into a SQL WHERE clause.

## Description
`pages/invoices.asp` reads the `q` query parameter and concatenates it into `sqlText`. Search
input that contains quotes or SQL syntax can alter the generated statement and may return
unexpected rows or expose provider errors.

## Steps to reproduce
1. Open `pages/invoices.asp`.
2. Search for `INV-00001` and verify normal matching behavior.
3. Submit an apostrophe or SQL expression as the search value.
4. Submit the search form.

## Actual result
The application may generate an invalid SQL statement, unexpected results, or a provider error.

## Expected result
All search input is treated as data. The search performs a parameterized query and does not expose
SQL syntax or provider details.

## Acceptance criteria
- A normal invoice number search returns matching invoices.
- Apostrophes and SQL expressions do not alter the query structure.
- Invalid or empty input does not expose database errors.
- The fix uses parameterized ADO commands or an equivalent safe provider API.

## Suspected location
- `pages/invoices.asp`
- `includes/database.inc`

## Regression tests
- Search for a known invoice number.
- Search for an existing customer name.
- Search with an apostrophe.
- Search with a SQL expression or quote character.
- Search with an empty value.

## Expected Code Analysis Agent Output

```json
{
  "root_cause": {
    "status": "confirmed",
    "file": "pages/invoices.asp",
    "function": "",
    "line_range": "9-16",
    "reason": "The q query parameter is concatenated directly into the InvoiceNumber and CustomerName LIKE clauses. User-controlled SQL syntax becomes part of the SQL statement instead of being passed as data.",
    "alternative_causes": [
      "Empty search input follows the separate unfiltered query path and is not the injection cause.",
      "Output encoding is separate from the unsafe SQL construction."
    ]
  },
  "single_problem_file": {
    "file": "pages/invoices.asp",
    "line_range": "9-16",
    "function": "",
    "snippet": "sqlText = \"SELECT TOP 50 * FROM InvoicesView WHERE InvoiceNumber LIKE '%\" & searchText & \"%' OR CustomerName LIKE '%\" & searchText & \"%' ...\"",
    "code_fix_suggestion": "Replace the concatenated WHERE clause with an ADODB.Command and bind the complete LIKE pattern as a parameter. Keep the empty-search branch unchanged."
  }
}
```

## Expected Code Development Agent Output

```json
{
  "patched_files": [
    {
      "file_path": "C:\\Users\\2000207829\\Downloads\\jira-agent-main\\jira-agent-main\\demo_application\\pages\\invoices.asp",
      "diff": "--- pages/invoices.asp\n+++ pages/invoices.asp\n@@ -9,16 +9,24 @@\n searchText = GetQueryValue(\"q\")\n Set connection = OpenDatabase()\n Set recordset = CreateRecordset()\n If searchText = \"\" Then\n   sqlText = \"SELECT TOP 50 * FROM InvoicesView ORDER BY InvoiceDate DESC\"\n   recordset.Open sqlText, connection, 1, 1\n Else\n-  ' BUG DEMO-103: user input is concatenated directly into the WHERE clause.\n-  sqlText = \"SELECT TOP 50 * FROM InvoicesView WHERE InvoiceNumber LIKE '%\" & searchText & \"%' OR CustomerName LIKE '%\" & searchText & \"%' ORDER BY InvoiceDate DESC\"\n-  recordset.Open sqlText, connection, 1, 1\n+  Dim command\n+  Dim searchPattern\n+  searchPattern = \"%\" & searchText & \"%\"\n+  Set command = Server.CreateObject(\"ADODB.Command\")\n+  command.ActiveConnection = connection\n+  command.CommandText = \"SELECT TOP 50 * FROM InvoicesView WHERE InvoiceNumber LIKE ? OR CustomerName LIKE ? ORDER BY InvoiceDate DESC\"\n+  Set invoiceParameter = command.CreateParameter(\"@invoiceSearch\", 200, 1, 400, searchPattern)\n+  Set customerParameter = command.CreateParameter(\"@customerSearch\", 200, 1, 400, searchPattern)\n+  command.Parameters.Append invoiceParameter\n+  command.Parameters.Append customerParameter\n+  Set recordset = command.Execute()"
    }
  ]
}
```
