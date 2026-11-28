// Live pop-up notifications at the bottom of the screen (e.g. someone reacted to your post).
(function () {
  const script = document.currentScript;
  const path = script && script.dataset.wsPath;
  if (!path || !window.WebSocket) return;
  const SHOW_MS = 8000;
  const MAX_SHOWN = 5;
  let stack;
  let retryDelay = 2000;

  function container() {
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "toast-stack";
      stack.setAttribute("role", "status");
      stack.setAttribute("aria-live", "polite");
      document.body.append(stack);
    }
    return stack;
  }

  function dismiss(toast) {
    toast.classList.add("leaving");
    setTimeout(() => toast.remove(), 250);
  }

  function show(note) {
    if (note.type === "more") { showMore(note.count); return; }
    if (note.type !== "reaction") return;
    const toast = document.createElement("a");
    toast.className = "toast";
    toast.href = note.url;
    const img = document.createElement("img");
    img.src = note.image;
    img.alt = note.reaction;
    img.width = 28;
    img.height = 28;
    const text = document.createElement("span");
    text.className = "toast-text";
    const who = document.createElement("strong");
    who.textContent = note.username;
    const topic = document.createElement("strong");
    topic.textContent = note.topic;
    text.append(who, ` reacted ${note.reaction} to your post in `, topic);
    const close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", "Dismiss");
    close.textContent = "×";
    close.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); dismiss(toast); });
    toast.append(img, text, close);
    place(toast);
  }

  function showMore(count) {
    const toast = document.createElement("div");
    toast.className = "toast";
    const text = document.createElement("span");
    text.className = "toast-text";
    text.textContent = `…and ${count} more reaction${count === 1 ? "" : "s"} to your posts while you were away.`;
    toast.append(text);
    place(toast);
  }

  function place(toast) {
    const box = container();
    box.append(toast);
    while (box.children.length > MAX_SHOWN) box.firstElementChild.remove();
    let timer = setTimeout(() => dismiss(toast), SHOW_MS);
    toast.addEventListener("mouseenter", () => clearTimeout(timer));
    toast.addEventListener("mouseleave", () => { timer = setTimeout(() => dismiss(toast), SHOW_MS / 2); });
  }

  function connect() {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${scheme}://${location.host}${path}`);
    socket.addEventListener("open", () => { retryDelay = 2000; });
    socket.addEventListener("message", (e) => {
      try { show(JSON.parse(e.data)); } catch (err) { /* ignore bad data */ }
    });
    socket.addEventListener("close", () => {
      setTimeout(connect, retryDelay);
      retryDelay = Math.min(retryDelay * 2, 60000);
    });
  }

  const missed = document.getElementById("missed-reactions");
  if (missed) {
    try {
      const data = JSON.parse(missed.textContent);
      (data.items || []).forEach(show);
      if (data.more) show({ type: "more", count: data.more });
    } catch (err) { /* ignore bad data */ }
  }

  connect();
})();
