// Success toast (#127): each toast leaves after TOAST_MS or when clicked.
// The text is set again after load so screen readers announce the status.
(function () {
  var TOAST_MS = 3000;
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function dismiss(toast) {
    if (!toast.isConnected) return;
    if (reduceMotion) { toast.remove(); return; }
    toast.classList.add("is-leaving");
    setTimeout(function () { toast.remove(); }, 260);
  }

  document.querySelectorAll("[data-toast]").forEach(function (toast) {
    var text = toast.querySelector(".toast-text");
    var message = text.textContent;
    text.textContent = "";
    setTimeout(function () { text.textContent = message; }, 50);
    toast.addEventListener("click", function () { dismiss(toast); });
    setTimeout(function () { dismiss(toast); }, TOAST_MS);
  });
})();
