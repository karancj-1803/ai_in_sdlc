<%
Option Explicit

Sub RenderLayoutStart(pageTitle)
%>
<a class="skip-link" href="#main-content">Skip to main content</a>
<header class="app-header">
  <div class="brand"><a href="/demo_application/default.asp">Classic ASP Demo</a></div>
  <nav class="main-nav" aria-label="Primary navigation">
    <a href="/demo_application/pages/customers.asp">Customers</a>
    <a href="/demo_application/pages/orders.asp">Orders</a>
    <a href="/demo_application/pages/products.asp">Products</a>
    <a href="/demo_application/pages/invoices.asp">Invoices</a>
    <a href="/demo_application/pages/reports.asp">Reports</a>
  </nav>
  <div class="user-menu">
    <% If IsLoggedIn() Then %>
      <a href="/demo_application/pages/profile.asp"><%= HTMLEncode(GetSessionValue("DisplayName")) %></a>
      <a href="/demo_application/pages/logout.asp">Logout</a>
    <% Else %>
      <a href="/demo_application/pages/login.asp">Login</a>
    <% End If %>
  </div>
</header>
<%
End Sub

Sub RenderLayoutEnd()
%>
<footer class="app-footer">
  <span><%= HTMLEncode(DemoAppTitle) %></span>
  <span>Environment: Demo</span>
  <span>Version 1.0.0</span>
</footer>
<%
End Sub

Sub RenderPageHeading(titleText, descriptionText)
%>
<header class="page-header" id="main-content">
  <p class="eyebrow">Classic ASP Demo</p>
  <h1><%= HTMLEncode(titleText) %></h1>
  <% If descriptionText <> "" Then %>
  <p class="page-description"><%= HTMLEncode(descriptionText) %></p>
  <% End If %>
</header>
<%
End Sub

Sub RenderFlashMessage()
    Dim message
    Dim level
    message = ConsumeFlashMessage()
    level = GetSessionValue("FlashLevel")
    If message <> "" Then
%>
<div class="flash-message <%= HTMLEncode(level) %>" role="alert">
  <%= HTMLEncode(message) %>
</div>
<%
    End If
End Sub

Sub RenderEmptyState(titleText, detailText)
%>
<div class="empty-state">
  <h2><%= HTMLEncode(titleText) %></h2>
  <p><%= HTMLEncode(detailText) %></p>
</div>
<%
End Sub
%>
<!-- layout include: skip link -->
<!-- layout include: application header -->
<!-- layout include: primary navigation -->
<!-- layout include: user menu -->
<!-- layout include: footer -->
<!-- layout include: page heading -->
<!-- layout include: flash message -->
<!-- layout include: empty state -->
