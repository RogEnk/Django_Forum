// "Report" buttons on posts, private messages and chat lines open a small form in a
// dialog. Without JavaScript the buttons are links to a page with the same form.
(function () {
  let dialog;

  function getDialog() {
    if (dialog) return dialog;
    dialog = document.createElement("dialog");
    dialog.className = "report-dialog";
    dialog.setAttribute("aria-label", "Report");
    dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
    document.body.append(dialog);
    return dialog;
  }

  function done(box, text) {
    box.replaceChildren();
    const p = document.createElement("p");
    p.className = "report-done";
    p.textContent = text;
    const close = document.createElement("button");
    close.type = "button";
    close.className = "button";
    close.textContent = "Close";
    close.addEventListener("click", () => box.close());
    box.append(p, close);
    close.focus();
  }

  async function open(url) {
    const box = getDialog();
    let response;
    try {
      response = await fetch(url, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
    } catch (err) { location.href = url; return; }
    const type = response.headers.get("Content-Type") || "";
    if (type.includes("json")) {
      const data = await response.json();
      done(box, data.message || data.error || "");
      box.showModal();
      return;
    }
    if (!response.ok) { location.href = url; return; }
    box.innerHTML = await response.text(); // our own server-rendered form
    const form = box.querySelector("[data-report-form]");
    const error = box.querySelector("[data-report-error]");
    box.querySelector("[data-report-cancel]").addEventListener("click", () => box.close());
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const button = form.querySelector("[type=submit]");
      button.disabled = true;
      try {
        const reply = await fetch(form.action, {
          method: "POST", body: new FormData(form), credentials: "same-origin",
          headers: { "X-Requested-With": "fetch" },
        });
        const data = await reply.json();
        if (data.ok) { done(box, data.message); return; }
        error.textContent = data.error || "Something went wrong. Please try again.";
      } catch (err) {
        error.textContent = "Couldn't send the report. Please try again.";
      }
      error.hidden = false;
      button.disabled = false;
    });
    box.showModal();
    const first = form.querySelector("input[type=radio]:checked") || form.querySelector("input");
    if (first) first.focus();
  }

  window.openReport = open;
  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-report]");
    if (!link || !window.HTMLDialogElement) return;
    e.preventDefault();
    open(link.href);
  });
})();
