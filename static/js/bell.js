// The notification bell in the header: a drop-down of the latest notifications,
// fetched when opened, and a count that notify.js keeps up to date live.
// Without JavaScript the bell is a plain link to the notifications page.
(function () {
  const bell = document.querySelector(".bell");
  if (!bell) return;
  const link = bell.querySelector(".bell-link");
  const menu = bell.querySelector(".bell-menu");
  const badge = bell.querySelector(".bell-count");
  let stale = true;

  function setCount(n) {
    badge.textContent = n;
    badge.hidden = !n;
    stale = true;
  }

  function close() {
    menu.hidden = true;
    link.setAttribute("aria-expanded", "false");
  }

  // Normally it hangs down to the left of the bell; when the header wraps and
  // the bell sits near the left edge, it hangs to the right instead.
  function place() {
    menu.classList.remove("from-left");
    if (menu.getBoundingClientRect().left < 8) menu.classList.add("from-left");
  }

  async function open() {
    menu.hidden = false;
    link.setAttribute("aria-expanded", "true");
    place();
    if (!stale) return;
    if (!menu.firstChild) menu.innerHTML = '<p class="muted bell-empty">Loading…</p>';
    try {
      const response = await fetch(bell.dataset.menuUrl, { headers: { "X-Requested-With": "fetch" } });
      if (!response.ok) throw new Error(response.status);
      menu.innerHTML = await response.text();
      stale = false;
    } catch (err) {
      location.href = link.href;
    }
  }

  link.addEventListener("click", (e) => {
    e.preventDefault();
    if (menu.hidden) open(); else close();
  });
  document.addEventListener("click", (e) => { if (!bell.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { close(); link.focus(); } });
  document.addEventListener("bell-count", (e) => setCount(e.detail));

  // "Mark all read" in the drop-down without leaving the page.
  menu.addEventListener("submit", async (e) => {
    const form = e.target.closest(".bell-mark-all");
    if (!form) return;
    e.preventDefault();
    try {
      const response = await fetch(form.action, {
        method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" },
      });
      const data = await response.json();
      setCount(data.unread);
      menu.querySelectorAll(".note.unread").forEach((n) => n.classList.remove("unread"));
      menu.querySelectorAll(".note-dot").forEach((n) => n.remove());
      form.remove();
    } catch (err) {
      form.submit();
    }
  });
})();
