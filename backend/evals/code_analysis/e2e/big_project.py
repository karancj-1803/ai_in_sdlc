"""Generates "Shopfront": one repository with every supported file type, one real defect in each.

Each module is a small working feature. The defect is an ordinary mistake, with no comment
that gives it away. FILES maps path -> source text; CASES (in cases.py) says which defect belongs
to which ticket and how to tell it is fixed.
"""
from pathlib import Path

FILES = {}


def add(path, text):
    FILES[path] = text.lstrip("\n")


# ---- Python: discount applied as a multiplier, not a reduction -------------------------
add("billing/discounts.py", '''
"""Coupon and loyalty discounts."""

COUPONS = {"SAVE10": 0.10, "SAVE25": 0.25, "VIP": 0.40}


def coupon_rate(code):
    return COUPONS.get(code.strip().upper(), 0.0)


def apply_discount(price, rate):
    """Return the price after a discount of `rate` (0.10 means 10% off)."""
    if rate < 0 or rate > 1:
        raise ValueError("rate must be between 0 and 1")
    return round(price * rate, 2)


def checkout_total(prices, code=""):
    rate = coupon_rate(code)
    return sum(apply_discount(p, rate) if rate else p for p in prices)
''')
add("billing/__init__.py", "")

# ---- JavaScript: cart total ignores quantity -------------------------------------------
add("web/static/js/cart.js", '''
// Shopping cart in the browser.
export function createCart() {
  const items = [];
  return {
    add(sku, price, quantity = 1) {
      const existing = items.find(i => i.sku === sku);
      if (existing) existing.quantity += quantity;
      else items.push({ sku, price, quantity });
    },
    remove(sku) {
      const at = items.findIndex(i => i.sku === sku);
      if (at >= 0) items.splice(at, 1);
    },
    total() {
      return items.reduce((sum, item) => sum + item.price, 0);
    },
    count() {
      return items.reduce((n, item) => n + item.quantity, 0);
    },
  };
}
''')

# ---- TypeScript: 1-based pages sliced as 0-based ----------------------------------------
add("web/src/pagination.ts", '''
export interface Page<T> {
  items: T[];
  page: number;
  pages: number;
}

export function paginate<T>(all: T[], page: number, size = 10): Page<T> {
  const pages = Math.max(1, Math.ceil(all.length / size));
  const current = Math.min(Math.max(page, 1), pages);
  const start = current * size;
  return { items: all.slice(start, start + size), page: current, pages };
}
''')

# ---- Java: integer division in an average -----------------------------------------------
add("services/java/com/shop/OrderStats.java", '''
package com.shop;

import java.util.List;

public class OrderStats {
    public static double averageOrderValue(List<Integer> orderTotalsInCents) {
        if (orderTotalsInCents.isEmpty()) {
            return 0.0;
        }
        int sum = 0;
        for (int cents : orderTotalsInCents) {
            sum += cents;
        }
        int average = sum / orderTotalsInCents.size();
        return average / 100.0;
    }
}
''')

# ---- C#: case-sensitive e-mail lookup ---------------------------------------------------
add("services/dotnet/CustomerRepository.cs", '''
using System.Collections.Generic;
using System.Linq;

namespace Shop.Data
{
    public class Customer
    {
        public int Id { get; set; }
        public string Email { get; set; }
        public string Name { get; set; }
    }

    public class CustomerRepository
    {
        private readonly List<Customer> _customers = new List<Customer>();

        public void Add(Customer customer) => _customers.Add(customer);

        public Customer FindByEmail(string email)
        {
            return _customers.FirstOrDefault(c => c.Email == email);
        }
    }
}
''')

# ---- PHP: password length boundary ------------------------------------------------------
add("site/register.php", '''
<?php
// Sign-up validation. Passwords must be at least 8 characters long.
function validate_registration(array $form): array {
    $errors = [];
    if (!filter_var($form['email'] ?? '', FILTER_VALIDATE_EMAIL)) {
        $errors[] = 'Enter a valid e-mail address.';
    }
    $password = $form['password'] ?? '';
    if (strlen($password) > 8) {
        $errors[] = 'Password must be at least 8 characters.';
    }
    if (($form['name'] ?? '') === '') {
        $errors[] = 'Name is required.';
    }
    return $errors;
}
''')

# ---- Classic ASP: free shipping threshold -----------------------------------------------
add("legacy/ship.asp", '''
<%
' Shipping charge. Orders of 100.00 and above ship free.
Function ShippingCharge(orderTotal)
  If orderTotal > 100 Then
    ShippingCharge = 0
  Else
    ShippingCharge = 7.5
  End If
End Function

Dim total
total = CDbl(Request.Form("total"))
Response.Write "Shipping: " & FormatCurrency(ShippingCharge(total))
%>
''')

# ---- VB.NET: percent used as a fraction of ten ------------------------------------------
add("services/vb/TaxCalc.vb", '''
Public Class TaxCalc
    Private Const DefaultRatePercent As Decimal = 8D

    Public Shared Function TaxFor(amount As Decimal, Optional ratePercent As Decimal = DefaultRatePercent) As Decimal
        Return Math.Round(amount * ratePercent / 10D, 2)
    End Function

    Public Shared Function GrossFor(amount As Decimal) As Decimal
        Return amount + TaxFor(amount)
    End Function
End Class
''')

# ---- JSP: due date column shows the issue date ------------------------------------------
add("site/webapp/invoice.jsp", '''
<%@ page contentType="text/html;charset=UTF-8" %>
<%@ taglib prefix="c" uri="http://java.sun.com/jsp/jstl/core" %>
<html><body>
<h1>Invoice ${invoice.number}</h1>
<table>
  <tr><th>Issued</th><th>Due</th><th>Amount</th></tr>
  <tr>
    <td>${invoice.issueDate}</td>
    <td>${invoice.issueDate}</td>
    <td>${invoice.amount}</td>
  </tr>
</table>
<c:if test="${invoice.overdue}"><p class="warn">This invoice is overdue.</p></c:if>
</body></html>
''')

# ---- SQL: revenue report counts unpaid invoices ----------------------------------------
add("database/reports/monthly_revenue.sql", '''
-- Revenue per month from paid invoices.
SELECT
    DATE_TRUNC('month', paid_at) AS month,
    SUM(amount)                  AS revenue,
    COUNT(*)                     AS invoices
FROM invoices
WHERE status <> 'PAID'
GROUP BY DATE_TRUNC('month', paid_at)
ORDER BY month;
''')
add("database/schema.sql", '''
CREATE TABLE customers (
    id        INTEGER PRIMARY KEY,
    email     VARCHAR(200) NOT NULL,
    name      VARCHAR(200) NOT NULL
);

CREATE TABLE invoices (
    id        INTEGER PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    amount    DECIMAL(10,2) NOT NULL,
    status    VARCHAR(10) CHECK (status IN ('OPEN', 'PAID', 'CANCELLED')),
    paid_at   TIMESTAMP
);
''')

# ---- PL/SQL: boundary when reserving the last items -------------------------------------
add("database/plsql/pkg_inventory.sql", '''
CREATE OR REPLACE PACKAGE BODY pkg_inventory AS
  PROCEDURE reserve_stock(p_sku IN VARCHAR2, p_qty IN NUMBER) IS
    v_stock NUMBER;
  BEGIN
    SELECT on_hand INTO v_stock FROM stock WHERE sku = p_sku FOR UPDATE;
    IF v_stock > p_qty THEN
      UPDATE stock SET on_hand = on_hand - p_qty WHERE sku = p_sku;
    ELSE
      RAISE_APPLICATION_ERROR(-20001, 'Not enough stock for ' || p_sku);
    END IF;
  END reserve_stock;
END pkg_inventory;
/
''')

# ---- HTML: submit button is not a submit button -----------------------------------------
add("site/contact.html", '''
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Contact us</title><link rel="stylesheet" href="static/css/site.css"></head>
<body>
<form action="/contact" method="post">
  <label for="msg-email">Your e-mail</label>
  <input id="msg-email" name="email" type="email" required>
  <label for="msg-body">Message</label>
  <textarea id="msg-body" name="message" required></textarea>
  <button type="button" class="primary">Send message</button>
</form>
</body>
</html>
''')

# ---- CSS: error text invisible -----------------------------------------------------------
add("site/static/css/site.css", '''
body { font-family: system-ui, sans-serif; margin: 0; color: #222; background: #fff; }
.primary { background: #0a58ca; color: #fff; border: 0; padding: .5rem 1rem; border-radius: 4px; }
.notice { background: #e7f1ff; border: 1px solid #b6d4fe; padding: .75rem; }
.error { color: #ffffff; background: #ffffff; border: 1px solid #f1aeb5; padding: .75rem; }
''')

# ---- XML: logging switched off -----------------------------------------------------------
add("config/logging.xml", '''
<?xml version="1.0" encoding="UTF-8"?>
<configuration>
  <appender name="file" class="FileAppender">
    <file>logs/shop.log</file>
  </appender>
  <root>
    <level value="OFF"/>
    <appender-ref ref="file"/>
  </root>
</configuration>
''')

# ---- JSON: zero timeout ------------------------------------------------------------------
add("config/app.json", '''
{
  "name": "shopfront",
  "http": {
    "port": 8080,
    "requestTimeoutSeconds": 0,
    "maxBodyKb": 512
  },
  "features": { "coupons": true, "wishlist": false }
}
''')

# ---- Go (not in the language registry): retries never run -------------------------------
add("tools/retry/retry.go", '''
package retry

import "time"

// Do calls fn up to attempts times, waiting between tries, and returns the last error.
func Do(attempts int, wait time.Duration, fn func() error) error {
	var err error
	for i := 1; i < attempts; i++ {
		if err = fn(); err == nil {
			return nil
		}
		time.Sleep(wait)
	}
	return err
}
''')

# ---- multi-file bug 1: the same rounding mistake in the server and in the browser -------
add("billing/money.py", '''
"""Money rounding used on receipts."""


def to_cents(amount):
    return int(amount * 100)


def format_amount(amount):
    cents = to_cents(amount)
    return f"{cents // 100}.{cents % 100:02d}"
''')
add("web/static/js/money.js", '''
// Money formatting shown in the cart; must agree with the server receipt.
export function toCents(amount) {
  return Math.floor(amount * 100);
}

export function formatAmount(amount) {
  const cents = toCents(amount);
  return `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
}
''')

# ---- multi-file bug 2: coupons expire a day early in app code and in the SQL report -----
add("billing/coupons.py", '''
from datetime import date


def is_valid(expires_on: date, today: date) -> bool:
    """A coupon is valid up to and including its expiry date."""
    return today < expires_on
''')
add("database/reports/active_coupons.sql", '''
-- Coupons that can still be used today (valid up to and including the expiry date).
SELECT code, discount_rate, expires_on
FROM coupons
WHERE expires_on > CURRENT_DATE
ORDER BY expires_on;
''')

# ---- multi-file bug 3: status spelled two ways between code and database ---------------
add("services/java/com/shop/OrderStatus.java", '''
package com.shop;

public enum OrderStatus {
    OPEN, PAID, CANCELED
}
''')
add("database/orders.sql", '''
CREATE TABLE orders (
    id     INTEGER PRIMARY KEY,
    status VARCHAR(10) CHECK (status IN ('OPEN', 'PAID', 'CANCELLED'))
);
''')

# ---- noise: unrelated working code in the same languages ---------------------------------
AREAS = "audit catalog media notifications search shipping support wishlist reviews loyalty".split()
for area in AREAS:
    cap = area.title()
    add(f"modules/{area}/service.py", f'''
class {cap}Service:
    def __init__(self, store):
        self.store = store

    def list_all(self):
        return sorted(self.store.values(), key=lambda row: row["id"])

    def find(self, key):
        return self.store.get(key)

    def count(self):
        return len(self.store)
''')
    add(f"modules/{area}/{area}.js", f'''
export function {area}Titles(rows) {{
  return rows.map(row => row.title.trim()).filter(Boolean);
}}

export function {area}ById(rows, id) {{
  return rows.find(row => row.id === id) || null;
}}
''')
    add(f"modules/{area}/{cap}Controller.java", f'''
package com.shop.modules;

import java.util.List;

public class {cap}Controller {{
    public int total(List<Integer> values) {{
        int sum = 0;
        for (int value : values) {{
            sum += value;
        }}
        return sum;
    }}
}}
''')
    add(f"modules/{area}/{cap}Repository.cs", f'''
using System.Collections.Generic;
using System.Linq;

namespace Shop.Modules
{{
    public class {cap}Repository
    {{
        private readonly List<string> _names = new List<string>();
        public void Add(string name) => _names.Add(name);
        public bool Has(string name) => _names.Any(n => string.Equals(n, name, System.StringComparison.OrdinalIgnoreCase));
    }}
}}
''')
    add(f"modules/{area}/{area}.sql", f'''
SELECT id, title, created_at
FROM {area}_items
WHERE deleted_at IS NULL
ORDER BY created_at DESC;
''')
    add(f"modules/{area}/{area}.php", f'''
<?php
function {area}_label(array $row): string {{
    return ucfirst(trim($row['title'] ?? 'untitled'));
}}
''')
    add(f"modules/{area}/{area}.html", f'''
<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{cap}</title></head>
<body><main><h1>{cap}</h1><ul id="{area}-list"></ul></main></body></html>
''')
    add(f"modules/{area}/{area}.css", f'''
#{area}-list {{ list-style: none; margin: 0; padding: 0; }}
#{area}-list li {{ padding: .25rem 0; border-bottom: 1px solid #ddd; }}
''')


def write(root: Path) -> Path:
    for rel, text in FILES.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return root


if __name__ == "__main__":
    import sys
    print(len(FILES), "files ->", write(Path(sys.argv[1])))
