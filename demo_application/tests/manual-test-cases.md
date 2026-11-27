# Manual Test Cases

## Authentication

1. Open login.asp.
2. Enter ADMIN and a valid password.
3. Submit and verify DEMO-101 behavior.
4. Enter admin and a valid password.
5. Submit and verify successful login.

## Customer management

1. Open customers.asp.
2. Search for Northwind.
3. Open a customer record.
4. Edit the customer name.
5. Confirm the record appears in the list.

## Order management

1. Open order-edit.asp.
2. Enter a valid customer ID.
3. Enter quantity 10 and unit price 100.
4. Verify the browser preview.
5. Submit and open order details.
6. Verify DEMO-102 total behavior.

## Invoice search

1. Open invoices.asp.
2. Search for INV-00001.
3. Verify matching results.
4. Enter an apostrophe.
5. Verify DEMO-103 does not break or reveal provider details.

## Inventory reservations

1. Open inventory.asp.
2. Reserve a quantity below availability.
3. Verify success.
4. Repeat with a quantity above availability.
5. Verify rejection.
6. Run concurrent reservations for the same stock for DEMO-104.

## Administration

1. Sign in as admin.
2. Open admin.asp.
3. Verify application details.
4. Verify active sessions.
5. Verify audit log entries.

## Support

1. Open support.asp.
2. Submit a short title and description.
3. Verify validation.
4. Submit valid text.
5. Verify success feedback.

## Reports

1. Open reports.asp.
2. Switch among Sales, Inventory, Customers, and Invoices.
3. Verify chart updates.
4. Verify report labels.

## Browser checks

- Desktop Chrome
- Desktop Edge
- Tablet viewport
- Mobile viewport
- Keyboard navigation

## Security checks

- Protected page redirects guests to login.
- Non-admin users receive an access denial.
- Output is HTML encoded.
- Search input is not concatenated in secure fixes.
