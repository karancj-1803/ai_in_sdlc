# DEMO-101: Login fails for usernames with uppercase letters

## Issue type
Bug

## Priority
High

## Environment
- Windows Server IIS
- Classic ASP
- SQL Server Express
- Chrome and Edge

## Summary
A valid user account cannot log in when the username is entered with uppercase letters.

## Description
The login page performs a case-sensitive lookup against the stored username and then applies
normalization in a way that is inconsistent with the data access provider. Mixed-case input
must resolve to the same account as lowercase input.

## Steps to reproduce
1. Open pages/login.asp.
2. Enter the demo username ADMIN in uppercase.
3. Enter a valid password.
4. Submit the form.

## Actual result
The login page returns "The username or password is incorrect".

## Expected result
The account should authenticate regardless of username letter case.

## Acceptance criteria
- ADMIN, admin, and mixed-case Admin all authenticate the same account.
- Invalid usernames still fail authentication.
- Password handling remains case-sensitive.
- The fix uses parameterized SQL and does not expose provider errors.

## Suspected location
- pages/login.asp
- includes/database.inc
- database/schema.sql

## Regression tests
- Login with lowercase username.
- Login with uppercase username.
- Login with mixed-case username.
- Login with unknown username.
- Login with wrong password.

## Expected Code Analysis Agent Output

```json
{
  "root_cause": {
    "status": "confirmed",
    "file": "pages/login.asp",
    "function": "",
    "line_range": "26-29",
    "reason": "The login username is normalized to lowercase, but the SQL lookup uses provider-sensitive LCase(UserName) behavior in an OLE DB metadata path. Mixed-case valid usernames can therefore miss the stored account.",
    "alternative_causes": [
      "The password comparison is only a concern if a matching user row is not found; password handling itself remains separate.",
      "Invalid usernames are not the cause of the mixed-case failure."
    ]
  },
  "single_problem_file": {
    "file": "pages/login.asp",
    "line_range": "26-29",
    "function": "",
    "snippet": "normalizedUsername = LCase(Trim(username))\nsqlText = \"SELECT ... FROM Users WHERE LCase(UserName)=...\"",
    "code_fix_suggestion": "Normalize the submitted username in application code and perform a parameterized lookup that does not depend on provider-sensitive SQL LCase behavior. Keep password comparison case-sensitive and preserve the existing error response."
  }
}
```

## Expected Code Development Agent Output

```json
{
  "patched_files": [
    {
      "file_path": "C:\\Users\\2000207829\\Downloads\\jira-agent-main\\jira-agent-main\\demo_application\\pages\\login.asp",
      "diff": "--- pages/login.asp\n+++ pages/login.asp\n@@ -26,7 +26,13 @@\n     normalizedUsername = LCase(Trim(username))\n     Set connection = OpenDatabase()\n     Set recordset = CreateRecordset()\n-    sqlText = \"SELECT UserId, DisplayName, RoleName, PasswordHash FROM Users WHERE LCase(UserName)='\" & SqlQuote(normalizedUsername) & \"'\"\n-    recordset.Open sqlText, connection, 1, 1\n+    Dim command\n+    Set command = Server.CreateObject(\"ADODB.Command\")\n+    command.ActiveConnection = connection\n+    command.CommandText = \"SELECT UserId, DisplayName, RoleName, PasswordHash FROM Users WHERE LCase(UserName)=? AND Status='A'\"\n+    Set parameter = command.CreateParameter(\"@username\", 200, 1, 100, normalizedUsername)\n+    command.Parameters.Append parameter\n+    Set recordset = command.Execute()"
    }
  ]
}
```
