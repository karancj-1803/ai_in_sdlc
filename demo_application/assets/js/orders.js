"use strict";

(function () {
  function readNumber(id) {
    var element = document.getElementById(id);
    if (!element) return 0;
    var value = Number(element.value);
    return isNaN(value) ? 0 : value;
  }

  function formatCurrency(value) {
    return "$" + value.toFixed(2);
  }

  function calculate() {
    var quantity = readNumber("quantity");
    var price = readNumber("unitPrice");
    var subtotal = quantity * price;
    var tax = subtotal * 0.08;
    var total = subtotal + tax;
    var subtotalElement = document.getElementById("subtotal");
    var taxElement = document.getElementById("tax");
    var totalElement = document.getElementById("total");
    if (subtotalElement) subtotalElement.textContent = formatCurrency(subtotal);
    if (taxElement) taxElement.textContent = formatCurrency(tax);
    if (totalElement) totalElement.textContent = formatCurrency(total);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var quantity = document.getElementById("quantity");
    var price = document.getElementById("unitPrice");
    if (quantity) quantity.addEventListener("input", calculate);
    if (price) price.addEventListener("input", calculate);
    calculate();
  });
})();
// orders script: strict mode
// orders script: number lookup
// orders script: invalid number handling
// orders script: currency formatting
// orders script: subtotal calculation
// orders script: tax calculation
// orders script: total calculation
// orders script: DOM updates
// orders script: input events
// orders script: initial calculation
// orders script: no server dependency
