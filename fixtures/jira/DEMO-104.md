# DEMO-104: Inventory reservation can oversell under concurrent requests

## Issue type
Bug

## Priority
Critical

## Environment
- Windows Server IIS
- Classic ASP
- SQL Server Express
- Chrome and Edge

## Summary
Concurrent inventory reservations can oversell available stock.

## Description
`pages/inventory.asp` reads available quantity and then performs a separate update. Because the
check and update are not atomic, two simultaneous requests can both pass the availability check
and reduce inventory below zero or beyond the stock limit.

## Steps to reproduce
1. Open `pages/inventory.asp`.
2. Select a product with known available quantity.
3. Submit one quantity below availability and verify success.
4. Repeat the request with a quantity above availability and verify rejection.
5. Run two concurrent requests against the same unit of available stock.

## Actual result
More than one concurrent request can succeed, or available inventory can become negative.

## Expected result
Exactly one concurrent request succeeds when only one unit is available. Inventory never becomes
negative, and rejected reservations leave inventory unchanged.

## Acceptance criteria
- Availability validation and inventory update occur atomically.
- Concurrent requests do not oversell stock.
- Available quantity never becomes negative.
- Rejected quantities leave inventory unchanged.
- The fix uses a conditional update or transaction.

## Suspected location
- `pages/inventory.asp`
- `includes/database.inc`

## Regression tests
- Reserve below available quantity.
- Reserve exactly the available quantity.
- Reserve above available quantity.
- Run concurrent reservations for the same stock.
- Verify reservation and inventory rows after concurrent requests.

## Expected Code Analysis Agent Output

```json
{
  "root_cause": {
    "status": "confirmed",
    "file": "pages/inventory.asp",
    "function": "",
    "line_range": "20-25",
    "reason": "Availability is read in one operation and inventory is reduced in a separate update. Concurrent requests can observe the same available quantity and both pass the check, allowing overselling.",
    "alternative_causes": [
      "Input validation is not the cause when productId and quantity are valid.",
      "The inventory view display is separate from reservation updates."
    ]
  },
  "single_problem_file": {
    "file": "pages/inventory.asp",
    "line_range": "20-29",
    "function": "",
    "snippet": "available = ExecuteScalar(\"SELECT AvailableQuantity FROM Inventory WHERE ProductId=...\")\nIf available >= quantity Then\n  ExecuteNonQuery \"UPDATE Inventory SET AvailableQuantity=AvailableQuantity-...\"",
    "code_fix_suggestion": "Replace the separate availability read and update with one conditional update that requires AvailableQuantity >= quantity. Atomically decrement AvailableQuantity and increment ReservedQuantity only when the update affects one row."
  }
}
```

## Expected Code Development Agent Output

```json
{
  "patched_files": [
    {
      "file_path": "C:\\Users\\2000207829\\Downloads\\jira-agent-main\\jira-agent-main\\demo_application\\pages\\inventory.asp",
      "diff": "--- pages/inventory.asp\n+++ pages/inventory.asp\n@@ -20,29 +20,29 @@\n   Else\n     Set connection = OpenDatabase()\n-    ' BUG DEMO-104: read then update is not atomic and can oversell concurrent reservations.\n-    recordset = \"\"\n-    Dim available\n-    available = ExecuteScalar(\"SELECT AvailableQuantity FROM Inventory WHERE ProductId=\" & productId)\n-    If available >= quantity Then\n-      ExecuteNonQuery \"UPDATE Inventory SET AvailableQuantity=AvailableQuantity-\" & quantity & \" WHERE ProductId=\" & productId\n+    Dim rowsAffected\n+    rowsAffected = ExecuteNonQuery(\"UPDATE Inventory SET AvailableQuantity=AvailableQuantity-\" & quantity & \", ReservedQuantity=ReservedQuantity+\" & quantity & \" WHERE ProductId=\" & productId & \" AND AvailableQuantity>=\" & quantity)\n+    If rowsAffected = 1 Then\n       SetFlashMessage \"Inventory reservation created.\", \"success\"\n     Else\n       errors = \"Insufficient inventory for reservation.\"\n     End If"
    }
  ]
}
```
