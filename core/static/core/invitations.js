// Envelope (#115): shows and hides the Invitations box below it.
// The server shows the box when an invitation has no answer yet; after a
// reply the page comes back with #invitation-<id>, so show it then too.
(function () {
  var toggle = document.querySelector(".invitations-toggle");
  var box = document.getElementById("invitations");
  var chevron = document.querySelector(".invitations-chevron");
  var body = document.getElementById("invitations-body");
  if (!toggle || !box) return;

  // Chevron (#116): collapse the list to the header, or expand it again.
  function expand(expanded) {
    if (!chevron || !body) return;
    body.hidden = !expanded;
    chevron.setAttribute("aria-expanded", String(expanded));
    chevron.setAttribute("aria-label", (expanded ? "Collapse" : "Expand") + " Invitations");
  }

  if (chevron) {
    chevron.addEventListener("click", function () {
      expand(body.hidden);
    });
  }

  // Received / Sent switch (#117): one list at a time; View All follows the mode.
  var viewAll = box.querySelector(".invitations-view-all");
  var modes = box.querySelectorAll(".invitations-switch button");
  Array.prototype.forEach.call(modes, function (button) {
    button.addEventListener("click", function () {
      Array.prototype.forEach.call(modes, function (other) {
        var chosen = other === button;
        other.setAttribute("aria-pressed", String(chosen));
        document.getElementById(other.getAttribute("aria-controls")).hidden = !chosen;
      });
      if (viewAll) viewAll.setAttribute("href", button.getAttribute("data-view-all"));
    });
  });

  function show(visible) {
    box.hidden = !visible;
    toggle.setAttribute("aria-expanded", String(visible));
  }

  // Load this before search.js: it rewrites the URL and drops the hash.
  var hash = window.location.hash;
  if (/^#invitations?(-|$)/.test(hash)) {
    show(true);
    // The browser could not jump to it while the box was hidden.
    var target = document.getElementById(hash.slice(1));
    if (target && target !== box) target.scrollIntoView({ block: "nearest" });
  }

  toggle.addEventListener("click", function () {
    var opening = box.hidden;
    show(opening);
    if (opening) expand(true); // asked to see invitations: show the list
  });

  // Escape closes the box and puts focus back on the envelope.
  box.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    show(false);
    toggle.focus();
  });
})();
