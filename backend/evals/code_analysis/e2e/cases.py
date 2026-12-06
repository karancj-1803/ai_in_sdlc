"""End-to-end cases: a ticket in a user's words, and a check that says the defect is really fixed.

check(root) -> list of problems (empty = fixed). `root` is the patched copy of the repository.
`min_files` is how many files a correct fix has to change (2 for the multi-file cases).
Tickets never name a file, function or line.
"""
import importlib.util
import re
from datetime import date
from pathlib import Path


def text(root, rel):
    return (Path(root) / rel).read_text(encoding="utf-8", errors="replace")


def needs(rel, pattern, label):
    def check(root):
        return [] if re.search(pattern, text(root, rel), re.S) else [f"{rel}: expected {label}"]
    return check


def forbids(rel, pattern, label):
    def check(root):
        return [f"{rel}: still has {label}"] if re.search(pattern, text(root, rel), re.S) else []
    return check


def python_module(root, rel):
    spec = importlib.util.spec_from_file_location("patched_" + Path(rel).stem, Path(root) / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def behaves(rel, probe, label):
    def check(root):
        try:
            return [] if probe(python_module(root, rel)) else [f"{rel}: {label}"]
        except Exception as exc:  # a fix that breaks the module is not a fix
            return [f"{rel}: {label} ({type(exc).__name__}: {exc})"]
    return check


def all_of(*checks):
    return lambda root: [problem for check in checks for problem in check(root)]


def spelled_alike(root):
    java = "CANCELLED" if "CANCELLED" in text(root, "services/java/com/shop/OrderStatus.java") else "CANCELED"
    sql = "CANCELLED" if "CANCELLED" in text(root, "database/orders.sql") else "CANCELED"
    return [] if java == sql else [f"OrderStatus.java says {java} but orders.sql says {sql}"]


def case(case_id, repo, summary, description, check, kind="single", min_files=1):
    return {"id": case_id, "repo": repo, "kind": kind, "min_files": min_files,
            "summary": summary, "description": description, "check": check}


REACT = [  # tickets DUM-4..7 are fetched from Jira, so only the check lives here
    case("DUM-4", "react", None, None, needs("src/App.jsx", r"toLowerCase\(\)|toLocale(Lower|Upper)Case|toUpperCase\(\)",
                                             "case-insensitive search")),
    case("DUM-7", "react", None, None, needs("src/App.jsx", r"!==", "delete keeps the other tasks")),
]

ASP = [
    case("ASP-TAX", "asp", "Order total does not include tax",
         "On the edit order page I enter quantity 10 and unit price 100. The preview shows $80 tax, but after "
         "saving, the orders list shows a total of $1,000 and no tax. The total should be $1,080 and the tax "
         "should be saved with the order.",
         all_of(needs("pages/order-edit.asp", r"totalAmount\s*=\s*subtotal\s*\+\s*taxAmount|totalAmount\s*=\s*taxAmount\s*\+\s*subtotal",
                      "total = subtotal + tax"),
                forbids("pages/order-edit.asp", r"TaxAmount=0", "the tax saved as 0"))),
    case("ASP-SQLI", "asp", "Invoice search breaks when I type an apostrophe",
         "Typing O'Brien in the invoice search box gives a database syntax error instead of searching for that text.",
         needs("pages/invoices.asp", r"Replace\(\s*searchText\s*,\s*\"'\"\s*,\s*\"''\"|CreateParameter|Parameters|SqlQuote\(\s*searchText\s*\)",
               "the search text escaped or passed as a parameter")),
]

BIG = [
    case("PY", "big", "Coupon charges me only the discount",
         "I applied coupon SAVE10 to a $50 item and the checkout total says $5.00. A 10% coupon should take 10% off, so $45.00.",
         behaves("billing/discounts.py", lambda m: m.apply_discount(50, 0.10) == 45.0 and m.checkout_total([50], "SAVE10") == 45.0,
                 "apply_discount(50, 0.10) should be 45.0")),
    case("JS", "big", "Cart total is wrong with more than one of the same item",
         "I added 3 of a $10 item. The cart count says 3 but the total shows $10 instead of $30.",
         needs("web/static/js/cart.js", r"item\.price\s*\*\s*item\.quantity|item\.quantity\s*\*\s*item\.price", "price * quantity")),
    case("TS", "big", "Page 1 of any list skips the first items",
         "On every list page 1 starts at the 11th item and the first 10 never appear. Page 2 starts at the 21st.",
         needs("web/src/pagination.ts", r"\(\s*current\s*-\s*1\s*\)\s*\*\s*size|current\s*\*\s*size\s*-\s*size", "a 0-based start")),
    case("JAVA", "big", "Average order value loses the cents",
         "With two orders of $10.00 and $10.01 the dashboard shows an average of $10.00 instead of $10.005.",
         forbids("services/java/com/shop/OrderStats.java", r"int\s+average\s*=\s*sum\s*/", "integer division")),
    case("CS", "big", "Customer lookup by e-mail fails when typed in capitals",
         "Support types JANE@EXAMPLE.COM and finds no customer, although jane@example.com is registered.",
         needs("services/dotnet/CustomerRepository.cs", r"ToLower|ToUpper|OrdinalIgnoreCase|IgnoreCase", "a case-insensitive comparison")),
    case("PHP", "big", "Sign-up takes a 3 letter password but refuses a 12 letter one",
         "On the sign-up page a password of 3 letters is accepted, but a 12 letter password gets the message "
         "'Password must be at least 8 characters'.",
         needs("site/register.php", r"strlen\(\$password\)\s*<\s*8|strlen\(\$password\)\s*<=\s*7|8\s*>\s*strlen\(\$password\)", "length < 8 is the error")),
    case("ASP", "big", "An order of exactly $100 is charged shipping",
         "The site says shipping is free from $100, but an order of exactly $100.00 is charged $7.50.",
         needs("legacy/ship.asp", r"orderTotal\s*>=\s*100", "orderTotal >= 100")),
    case("VB", "big", "Tax is far too high",
         "An 8% tax on a $200 order shows $160.00 of tax instead of $16.00.",
         needs("services/vb/TaxCalc.vb", r"/\s*100", "division by 100")),
    case("JSP", "big", "Invoice page shows the due date equal to the issue date",
         "On the invoice page the Due column always shows the same date as the Issued column.",
         needs("site/webapp/invoice.jsp", r"invoice\.dueDate", "the due date in the Due column")),
    case("SQL", "big", "Monthly revenue report includes unpaid invoices",
         "The monthly revenue figures are much higher than what we collected; it seems to count invoices that were not paid.",
         all_of(needs("database/reports/monthly_revenue.sql", r"status\s*=\s*'PAID'", "status = 'PAID'"),
                forbids("database/reports/monthly_revenue.sql", r"<>\s*'PAID'", "<> 'PAID'"))),
    case("PLSQL", "big", "Cannot reserve the last items in stock",
         "When 5 units are in stock, reserving exactly 5 fails with 'Not enough stock'. Reserving 4 works.",
         needs("database/plsql/pkg_inventory.sql", r"v_stock\s*>=\s*p_qty|p_qty\s*<=\s*v_stock", "stock >= quantity")),
    case("HTML", "big", "The Send message button on the contact page does nothing",
         "I fill in the contact form and click Send message. Nothing happens and no message arrives.",
         needs("site/contact.html", r"<button[^>]*type=\"submit\"|<button(?![^>]*type=)[^>]*>", "a submit button")),
    case("CSS", "big", "Error messages cannot be read",
         "Validation error messages appear as an empty box with a border. I cannot see any text in them.",
         forbids("site/static/css/site.css", r"\.error\s*\{[^}]*\bcolor:\s*#fff(?:fff)?\s*;[^}]*background:\s*#fff(?:fff)?\b",
                 "white text on a white background")),
    case("XML", "big", "No log file is written",
         "The logs folder stays empty in production even though the app is running and errors happen.",
         needs("config/logging.xml", r"<level value=\"(?!OFF)[A-Za-z]+\"", "a logging level other than OFF")),
    case("JSON", "big", "Every request times out right away",
         "All API requests fail immediately with a timeout, even tiny ones, since the last configuration change.",
         needs("config/app.json", r"\"requestTimeoutSeconds\"\s*:\s*[1-9]", "a non-zero timeout")),
    case("GO", "big", "The retry helper tries one time too few",
         "When I ask for 3 attempts it only tries 2 times, and with 1 attempt it never tries at all.",
         needs("tools/retry/retry.go", r"i\s*<=\s*attempts|i\s*:=\s*0;\s*i\s*<\s*attempts", "attempts tries")),
    case("MULTI-MONEY", "big", "Amounts are one cent short on the website and on the emailed receipt",
         "A $0.29 item shows as $0.28 in the cart and on the receipt. Other amounts are also a cent short.",
         all_of(behaves("billing/money.py", lambda m: m.format_amount(0.29) == "0.29" and m.format_amount(1.15) == "1.15",
                        "format_amount(0.29) should be '0.29'"),
                needs("web/static/js/money.js", r"Math\.round", "rounding in the browser too")),
         kind="multi", min_files=2),
    case("MULTI-COUPON", "big", "Coupons stop working a day too early",
         "A coupon that expires on the 31st does not work on the 31st, and the active coupons report also leaves it out that day.",
         all_of(behaves("billing/coupons.py", lambda m: m.is_valid(date(2026, 1, 31), date(2026, 1, 31)) and not m.is_valid(date(2026, 1, 30), date(2026, 1, 31)),
                        "is_valid should accept the expiry date itself"),
                needs("database/reports/active_coupons.sql", r"expires_on\s*>=\s*CURRENT_DATE", "expires_on >= CURRENT_DATE")),
         kind="multi", min_files=2),
    case("MULTI-STATUS", "big", "Cancelling an order fails with a database error",
         "Cancelling an order throws a constraint violation from the database.",
         spelled_alike, kind="multi", min_files=1),
]

CASES = {c["id"]: c for c in REACT + ASP + BIG}
