// Going status (#84, #167): saves the Going / Maybe / Not going buttons on the
// event page and in the map's event window. One delegated handler, because the
// window's HTML is inserted after page load. The server decides who may answer;
// this only posts. Choosing the filled button again clears the answer.
(function () {
  function show(box, status) {
    box.dataset.saved = status;
    box.querySelectorAll(".going-answer").forEach(function (button) {
      button.setAttribute("aria-pressed", button.value === status ? "true" : "false");
    });
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest(".going-answer") : null;
    if (!button) return;
    var box = button.closest(".event-going");
    if (!box || button.disabled) return;
    var status = box.querySelector(".going-status");
    var buttons = box.querySelectorAll(".going-answer");
    var wanted = button.value === (box.dataset.saved || "") ? "" : button.value;
    var body = new URLSearchParams();
    body.set("status", wanted);
    buttons.forEach(function (b) { b.disabled = true; });
    status.textContent = "Saving…";

    fetch(box.dataset.goingUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "X-CSRFToken": box.dataset.csrf,
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: body.toString(),
    }).then(function (response) {
      return response.json().then(function (payload) {
        if (!response.ok) throw new Error(payload.error || "failed");
        return payload;
      });
    }).then(function (payload) {
      show(box, payload.status);  // only what the server really saved
      status.textContent = payload.status ? "Saved" : "Answer cleared";
    }).catch(function (error) {
      // Nothing was changed on screen, so it still shows what is really saved.
      status.textContent = error.message && error.message !== "failed" && error.message !== "Failed to fetch"
        ? error.message : "Couldn't save. Try again.";
    }).then(function () {
      buttons.forEach(function (b) { b.disabled = false; });
    });
  });
})();
