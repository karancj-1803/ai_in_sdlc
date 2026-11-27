"use strict";

(function () {
  function animateChart(chart) {
    var bars = chart.querySelectorAll(".bar");
    for (var i = 0; i < bars.length; i += 1) {
      bars[i].style.transition = "height 300ms ease";
    }
  }

  function renderReportLabel() {
    var chart = document.querySelector(".report-chart");
    if (!chart) return;
    var reportName = chart.getAttribute("data-report") || "report";
    chart.setAttribute("aria-label", reportName + " trend chart");
  }

  document.addEventListener("DOMContentLoaded", function () {
    var chart = document.querySelector(".report-chart");
    if (chart) animateChart(chart);
    renderReportLabel();
  });
})();
// chart script: strict mode
// chart script: bar animation
// chart script: transition style
// chart script: report label
// chart script: data attribute
// chart script: accessibility label
// chart script: DOM ready
