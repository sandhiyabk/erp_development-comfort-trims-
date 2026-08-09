// Comfort Auto Trims - Material Master Workbench
// Minimal vanilla JS: HTMX CSRF wiring, toast notifications, drawer toggling.
// No business logic lives here.

(function () {
  "use strict";

  // --- CSRF: attach the token to every HTMX request (django-htmx pattern) ---
  document.body.addEventListener("htmx:configRequest", function (evt) {
    var tokenInput = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (tokenInput) {
      evt.detail.headers["X-CSRFToken"] = tokenInput.value;
    }
  });

  // --- Toast notifications fired via the HX-Trigger 'toast' event ----------
  function showToast(message, type) {
    var container = document.getElementById("toast-container");
    if (!container) return;
    var toast = document.createElement("div");
    toast.className = "toast toast-" + (type || "success");
    toast.textContent = message;
    container.appendChild(toast);
    // Animate in
    requestAnimationFrame(function () {
      toast.classList.add("toast-show");
    });
    setTimeout(function () {
      toast.classList.remove("toast-show");
      setTimeout(function () {
        toast.remove();
      }, 250);
    }, 3500);
  }

  document.body.addEventListener("toast", function (evt) {
    var payload = evt.detail || {};
    showToast(payload.message, payload.type);
  });

  // --- Off-canvas activity drawer ------------------------------------------
  function openDrawer() {
    var drawer = document.getElementById("activity-drawer");
    if (drawer) drawer.classList.add("drawer-open");
  }
  function closeDrawer() {
    var drawer = document.getElementById("activity-drawer");
    if (drawer) drawer.classList.remove("drawer-open");
  }
  document.addEventListener("click", function (evt) {
    if (evt.target.matches("[data-open-drawer]")) openDrawer();
    if (evt.target.matches("[data-close-drawer]")) closeDrawer();
    if (
      evt.target.matches("#drawer-overlay") ||
      evt.target.matches("#drawer-close")
    ) {
      closeDrawer();
    }
  });
  document.addEventListener("keydown", function (evt) {
    if (evt.key === "Escape") closeDrawer();
  });

  // --- Reject-form reveal (pure UI toggling) --------------------------------
  document.addEventListener("click", function (evt) {
    var toggle = evt.target.closest("[data-toggle-reject]");
    if (!toggle) return;
    var target = document.getElementById(toggle.getAttribute("data-toggle-reject"));
    if (target) target.hidden = !target.hidden;
  });

  // --- Delete confirmation (pure UI, actual rules enforced server-side) -----
  document.addEventListener("click", function (evt) {
    var form = evt.target.closest("form[data-confirm]");
    if (form && !window.confirm(form.getAttribute("data-confirm"))) {
      evt.preventDefault();
      evt.stopImmediatePropagation();
    }
  });
})();
