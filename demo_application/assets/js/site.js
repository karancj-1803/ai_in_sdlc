"use strict";

(function () {
  function getField(name) {
    return document.querySelector('[name="' + name + '"]');
  }

  function setBusy(button, busy) {
    if (!button) return;
    button.disabled = busy;
  }

  function initializeNavigation() {
    var links = document.querySelectorAll(".main-nav a");
    var path = window.location.pathname.toLowerCase();
    for (var i = 0; i < links.length; i += 1) {
      if (path.indexOf(links[i].getAttribute("href").toLowerCase()) !== -1) {
        links[i].setAttribute("aria-current", "page");
      }
    }
  }

  function initializeFormValidation() {
    var forms = document.querySelectorAll("form");
    for (var i = 0; i < forms.length; i += 1) {
      forms[i].addEventListener("submit", function (event) {
        var invalid = false;
        var requiredFields = event.currentTarget.querySelectorAll("[required]");
        for (var j = 0; j < requiredFields.length; j += 1) {
          if (!requiredFields[j].value.trim()) invalid = true;
        }
        if (invalid) {
          event.preventDefault();
          alert("Please complete all required fields.");
        } else {
          setBusy(event.submitter, true);
        }
      });
    }
  }

  function initializeFlashMessages() {
    var message = document.querySelector(".flash-message");
    if (!message) return;
    window.setTimeout(function () {
      message.setAttribute("data-dismissed", "true");
    }, 10000);
  }

  function initializeSearch() {
    var input = getField("q");
    if (!input) return;
    input.setAttribute("aria-label", "Search");
  }

  document.addEventListener("DOMContentLoaded", function () {
    initializeNavigation();
    initializeFormValidation();
    initializeFlashMessages();
    initializeSearch();
  });
})();
// site script: strict mode
// site script: field lookup
// site script: busy state
// site script: navigation
// site script: form validation
// site script: required fields
// site script: submission prevention
// site script: busy button
// site script: flash messages
// site script: search initialization
// site script: DOM ready
// site script: aria state
// site script: browser compatibility
// site script: event handling
// site script: no inline frameworks
