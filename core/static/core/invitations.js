// Envelope (#115): shows and hides the Invitations box below it.
// The server shows the box when an invitation has no answer yet; after a
// reply the page comes back with #invitation-<id>, so show it then too.
(function () {
  var toggle = document.querySelector(".invitations-toggle");
  var box = document.getElementById("invitations");
  if (!toggle || !box) return;

  function show(visible) {
    box.hidden = !visible;
    if (visible) box.open = true; // opening from the envelope always shows the list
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
    show(box.hidden);
  });

  // Escape closes the box and puts focus back on the envelope.
  box.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    show(false);
    toggle.focus();
  });
})();
