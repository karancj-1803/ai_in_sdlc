# Bug Verification Guide

This guide identifies where to reproduce and verify each injected bug.

## DEMO-101

Primary file: pages/login.asp.

Test uppercase, lowercase, and mixed-case usernames. A correct implementation will normalize
both stored and submitted usernames and use parameterized lookup. A password mismatch must
continue to fail.

## DEMO-102

Primary file: pages/order-edit.asp.

Create an order with quantity 10 and unit price 100. The browser preview should show $80 tax.
The server must persist $80 tax and $1,080 total, not only a subtotal.

## DEMO-103

Primary file: pages/invoices.asp.

Submit a quote character or SQL expression. The application must treat it as data and produce
no database syntax error or unexpected data. Parameterized ADO commands are required.

## DEMO-104

Primary file: pages/inventory.asp.

Run two concurrent requests against one unit. Exactly one request should succeed and inventory
must never become negative. The fix should use an atomic conditional update or transaction.

## Evidence format

Record the issue ID, test date, tester, environment, steps, actual result, expected result,
screenshots or logs, and pass/fail status.

## Exit criteria

- No critical or high bug remains open.
- The four regression scenarios pass.
- Security tests show no SQL structure manipulation.
- Concurrent reservation tests show no overselling.
