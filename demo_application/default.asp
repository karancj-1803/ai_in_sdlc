<%@ Language=VBScript %>
<% Option Explicit %>
<!--#include file="includes/config.inc"-->
<!--#include file="includes/database.inc"-->
<!--#include file="includes/session.inc"-->
<!--#include file="includes/layout.inc"-->
<%
Dim pageTitle
Dim greeting
Dim currentUser
pageTitle = "Dashboard"
currentUser = GetSessionValue("DisplayName")
If currentUser = "" Then currentUser = "Guest"
End Sub

greeting = "Welcome back, " & HTMLEncode(currentUser)

Sub RenderKpiCards
%>
<section class="kpi-grid" aria-label="Key performance indicators">
  <article class="kpi-card">
    <span class="kpi-label">Open orders</span>
    <strong class="kpi-value" id="open-orders">128</strong>
  </article>
  <article class="kpi-card">
    <span class="kpi-label">Customers</span>
    <strong class="kpi-value" id="customer-count">2,450</strong>
  </article>
  <article class="kpi-card">
    <span class="kpi-label">Inventory alerts</span>
    <strong class="kpi-value" id="inventory-alert-count">14</strong>
  </article>
  <article class="kpi-card">
    <span class="kpi-label">Today sales</span>
    <strong class="kpi-value" id="today-sales">$42,780</strong>
  </article>
</section>
<%
End Sub
%>
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title><%= pageTitle %> | Classic ASP Demo</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <link rel="stylesheet" href="assets/css/site.css">
  <script src="assets/js/site.js" defer></script>
</head>
<body>
<% RenderLayoutStart pageTitle %>
<main class="page-shell">
  <header class="page-header">
    <div>
      <p class="eyebrow">Operations overview</p>
      <h1><%= greeting %></h1>
    </div>
  </header>
  <% RenderKpiCards %>
  <section class="dashboard-grid">
    <article class="panel">
      <h2>Recent orders</h2>
      <table class="data-table">
        <thead><tr><th>Order</th><th>Customer</th><th>Status</th><th>Total</th></tr></thead>
        <tbody>
          <tr><td><a href="pages/order-details.asp?id=1001">#1001</a></td><td>Northwind Traders</td><td>Paid</td><td>$1,240.00</td></tr>
          <tr><td><a href="pages/order-details.asp?id=1002">#1002</a></td><td>Fabrikam Ltd</td><td>Processing</td><td>$860.50</td></tr>
          <tr><td><a href="pages/order-details.asp?id=1003">#1003</a></td><td>Contoso LLC</td><td>Shipped</td><td>$3,310.25</td></tr>
        </tbody>
      </table>
    </article>
    <article class="panel">
      <h2>Inventory warnings</h2>
      <ul class="activity-list">
        <li><strong>ASP-104</strong> <span>Printer cable below reorder point</span></li>
        <li><strong>ASP-229</strong> <span>USB headset reserved quantity is high</span></li>
        <li><strong>ASP-311</strong> <span>Shipping label stock is depleted</span></li>
      </ul>
    </article>
  </section>
</main>
<% RenderLayoutEnd %>
</body>
</html>
<!-- dashboard layout section: primary metrics -->
<!-- dashboard layout section: recent orders -->
<!-- dashboard layout section: inventory alerts -->
<!-- dashboard layout section: user greeting -->
<!-- dashboard layout section: role visibility -->
<!-- dashboard layout section: cache status -->
<!-- dashboard layout section: support shortcuts -->
<!-- dashboard layout section: report shortcuts -->
<!-- dashboard layout section: navigation links -->
<!-- dashboard layout section: date summary -->
<!-- dashboard layout section: system status -->
<!-- dashboard layout section: pending approvals -->
<!-- dashboard layout section: document summary -->
<!-- dashboard layout section: invoice summary -->
<!-- dashboard layout section: product summary -->
<!-- dashboard layout section: customer summary -->
<!-- dashboard layout section: sales summary -->
<!-- dashboard layout section: audit summary -->
<!-- dashboard layout section: accessibility status -->
<!-- dashboard layout section: mobile layout -->
<!-- dashboard layout section: print layout -->
<!-- dashboard layout section: telemetry placeholder -->
<!-- dashboard layout section: release marker -->
<!-- dashboard layout section: environment marker -->
<!-- dashboard layout section: footer marker -->
