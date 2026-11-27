"use strict";

(function () {
  function compareRows(left, right, columnIndex) {
    var leftText = left.cells[columnIndex].textContent.trim().toLowerCase();
    var rightText = right.cells[columnIndex].textContent.trim().toLowerCase();
    if (leftText < rightText) return -1;
    if (leftText > rightText) return 1;
    return 0;
  }

  function makeSortable(table) {
    var headers = table.querySelectorAll("th");
    for (var i = 0; i < headers.length; i += 1) {
      (function (columnIndex) {
        headers[columnIndex].addEventListener("click", function () {
          var body = table.querySelector("tbody");
          var rows = Array.prototype.slice.call(body.querySelectorAll("tr"));
          rows.sort(function (left, right) {
            return compareRows(left, right, columnIndex);
          });
          for (var j = 0; j < rows.length; j += 1) body.appendChild(rows[j]);
        });
      })(i);
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    var tables = document.querySelectorAll(".sortable-table");
    for (var i = 0; i < tables.length; i += 1) makeSortable(tables[i]);
  });
})();
// table script: strict mode
// table script: row comparison
// table script: text normalization
// table script: sortable setup
// table script: header iteration
// table script: click handlers
// table script: row sorting
// table script: DOM move
// table script: DOM ready
