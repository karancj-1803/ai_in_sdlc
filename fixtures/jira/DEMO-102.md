# DEMO-102: Order total omits the tax surcharge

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
A submitted order's persisted total omits the 8% tax surcharge.

## Description
The order edit page calculates a subtotal and tax amount for preview, but the value assigned to
`totalAmount` excludes tax. The browser preview and persisted order value can therefore disagree
with the amount that should be charged.

## Steps to reproduce
1. Open `pages/order-edit.asp`.
2. Enter a valid customer ID.
3. Enter quantity `10` and unit price `100`.
4. Review the preview and submit the order.

## Actual result
The preview or persisted order displays/saves a total based only on the subtotal rather than
subtotal plus tax.

## Expected result
For quantity `10` at unit price `100`:
- Subtotal is `$1,000.00`.
- Tax is `$80.00`.
- Total is `$1,080.00`.

## Acceptance criteria
- The browser preview shows the correct tax and total.
- The server persists the correct tax and total.
- Existing order validation remains unchanged.
- Parameterized or provider-safe database operations remain in use.

## Suspected location
- `pages/order-edit.asp`
- `includes/database.inc`

## Regression tests
- Submit quantity `10`, unit price `100`.
- Submit another valid quantity and unit price.
- Submit invalid quantity or unit price.
- Reopen the saved order and verify the values.

## Expected Code Analysis Agent Output

```json
{
  "root_cause": {
    "status": "confirmed",
    "file": "pages/order-edit.asp",
    "function": "",
    "line_range": "26-29",
    "reason": "The page calculates taxAmount but assigns totalAmount = subtotal. Both insert and update paths also persist TaxAmount and TotalAmount inconsistently, making the preview and saved order omit the 8% surcharge.",
    "alternative_causes": [
      "The existing order validation is not the cause; valid quantity and unit-price submissions reach the calculation and persistence paths.",
      "Currency formatting does not cause the incorrect persisted values."
    ]
  },
  "single_problem_file": {
    "file": "pages/order-edit.asp",
    "line_range": "26-39",
    "function": "",
    "snippet": "taxAmount = subtotal * taxRate\ntotalAmount = subtotal",
    "code_fix_suggestion": "Set totalAmount = subtotal + taxAmount and persist the calculated taxAmount and totalAmount for both insert and update operations."
  }
}
```

## Expected Code Development Agent Output

```json
{
  "patched_files": [
    {
      "file_path": "C:\\Users\\2000207829\\Downloads\\jira-agent-main\\jira-agent-main\\demo_application\\pages\\order-edit.asp",
      "diff": "--- pages/order-edit.asp\n+++ pages/order-edit.asp\n@@ -26,14 +26,14 @@\n taxAmount = subtotal * taxRate\n ' BUG DEMO-102: totalAmount excludes the tax surcharge for all submitted orders.\n-totalAmount = subtotal\n+totalAmount = subtotal + taxAmount\n If isPost Then\n   errors = ValidateOrder(quantity, unitPrice)\n   If errors = \"\" And customerId <= 0 Then errors = \"A customer is required.<br>\"\n   If errors = \"\" Then\n     Dim connection\n     Set connection = OpenDatabase()\n     If orderId > 0 Then\n-      connection.Execute \"UPDATE Orders SET CustomerId=\" & customerId & \" , Quantity=...\" & \" , TaxAmount=0,TotalAmount=\" & totalAmount & \" WHERE OrderId=\" & orderId\n+      connection.Execute \"UPDATE Orders SET CustomerId=\" & customerId & \" , Quantity=...\" & \" , TaxAmount=\" & taxAmount & \" ,TotalAmount=\" & totalAmount & \" WHERE OrderId=\" & orderId\n     Else\n-      connection.Execute \"INSERT INTO Orders(...,TaxAmount,TotalAmount,...) VALUES (...,0,\" & totalAmount & \" ,...)\"\n+      connection.Execute \"INSERT INTO Orders(...,TaxAmount,TotalAmount,...) VALUES (...,\" & taxAmount & \",\" & totalAmount & \" ,...)\""
    }
  ]
}
```
