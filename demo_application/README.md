# Classic ASP Demo Application

## Purpose

This is a deliberately rich sample Classic ASP application for testing repository-aware
SDLC agents. It includes VBScript pages, server-side includes, client scripts,
stylesheets, database setup files, test documentation, and four intentional defects.

## Run requirements

- Windows IIS with Classic ASP enabled
- Microsoft VBScript engine
- SQL Server Express or SQL Server LocalDB
- An application pool using the 32-bit bitness setting if a 32-bit provider is required
- ODBC or OLE DB provider used by the connection string

## Setup

1. Copy this folder beneath an IIS website or virtual directory.
2. Create a SQL Server database named DemoClassicAsp.
3. Run the scripts in the database folder.
4. Review includes/config.asp and update the connection settings.
5. Enable directory browsing only for development environments.
6. Browse to default.asp.

## Demo modules

- Dashboard
- Customer directory
- Customer details
- Orders
- Order details
- Products
- Product details
- Inventory
- Invoices
- Reports
- Support tickets
- User profile
- Administration
- Login and logout
- System health

## Intentional defects

The repository contains four documented defects. They are not hidden from source code,
but the issues must be inferred, reproduced, and fixed from the application evidence.

- DEMO-101: Login fails for users with uppercase usernames.
- DEMO-102: Order total omits the tax surcharge.
- DEMO-103: Invoice search is vulnerable to SQL injection.
- DEMO-104: Inventory reservation can oversell under concurrent requests.

## Project structure

The application uses the traditional Classic ASP layout:

- pages/*.asp contains page-level request handling and presentation.
- includes/*.inc contains server-side partials and shared VBScript functions.
- assets/css/*.css contains presentation rules.
- assets/js/*.js contains browser behavior.
- database/*.sql contains schema and seed scripts.
- fixtures/jira/*.md contains Jira-style issue descriptions.
- tests/*.md contains test evidence and acceptance procedures.

## Security notes

- Never deploy the included demo credentials to production.
- The SQL injection defect is intentionally present in one search screen.
- Parameterized ADO command objects should be used for all database input.
- Authentication checks must exist on protected pages.
- Session values should be refreshed after privilege changes.

## Data conventions

- Prices are stored as decimal values.
- Active rows use the status value A.
- Dates are stored as SQL Server datetime values.
- Business identifiers use decimal integers.
- Currency formatting is presentation-only.

## Browser support

The HTML is intended for evergreen browsers and does not depend on an SPA framework.

## Developer conventions

- Use Option Explicit in every page and include file.
- Encode output with HTMLEncode before writing to HTML.
- Use Server.CreateObject("ADODB.Connection") for database access.
- Close recordsets and connections before exit.
- Keep HTML classes stable for test automation.
- Do not concatenate user input into SQL statements.

## Testing checklist

- Verify login and logout.
- Verify customer record validation.
- Verify order creation and editing.
- Verify inventory updates.
- Verify invoice search.
- Verify report totals.
- Verify role-based navigation.
- Verify session timeout behavior.

## Architecture notes

The application follows a small MVC-inspired structure while remaining compatible with
classic IIS hosting. ASP pages act as controllers and views. Includes contain reusable
layout, data access, validation, and formatting behavior.

## Error handling

Pages enable source error handling when possible and route unexpected server errors to
the common error page. Database failures should return a generic message and not expose
provider details to end users.

## Release readiness

Before deployment, remove demo accounts, rotate credentials, review the connection
string, enable HTTPS, disable detailed errors, add logging, and validate all known bugs.

## Maintenance

Keep each page under a clear responsibility. Add shared behavior to includes rather than
duplicating the implementation across pages. Maintain Jira issue documents alongside
fixes so the regression suite is easy to understand.
