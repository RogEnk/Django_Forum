// Live pop-up notifications at the bottom of the screen (someone reacted to your
// post, @mentioned you, or sent you a private message). The page also tells the server whether
// it is in view, so a message that popped up here isn't emailed as well.
(function () {
  const script = document.currentScript;
  const path = script && script.dataset.wsPath;
  if (!path || !window.WebSocket) return;
  const SHOW_MS = 8000;
  const MAX_SHOWN = 5;
  const VIEW_PING_MS = 60000;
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

  function closeButton(toast) {
    const close = document.createElement("button");
    close.type = "button";
    close.className = "toast-close";
    close.setAttribute("aria-label", "Dismiss");
    close.textContent = "×";
    close.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); dismiss(toast); });
    return close;
  }

  function showMessage(note) {
    const toast = document.createElement("a");
    toast.className = "toast toast-message";
    toast.href = note.url;
    const icon = document.createElement("span");
    icon.className = "toast-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = "✉";
    const text = document.createElement("span");
    text.className = "toast-text";
    const who = document.createElement("strong");
    who.textContent = note.username;
    const title = document.createElement("strong");
    title.textContent = note.title;
    text.append(who, " sent you a message: ", title);
    if (note.excerpt) {
      const excerpt = document.createElement("span");
      excerpt.className = "toast-excerpt";
      excerpt.textContent = note.excerpt;
      text.append(excerpt);
    }
    toast.append(icon, text, closeButton(toast));
    place(toast, true); // stays until dismissed or tapped: it may stand in for the email
  }

  function showMention(note) {
    const toast = document.createElement("a");
    toast.className = "toast toast-mention";
    toast.href = note.url;
    const icon = document.createElement("span");
    icon.className = "toast-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = "@";
    const text = document.createElement("span");
    text.className = "toast-text";
    const who = document.createElement("strong");
    who.textContent = note.username;
    const where = document.createElement("strong");
    where.textContent = note.where;
    text.append(who, " mentioned you in ", where);
    toast.append(icon, text, closeButton(toast));
    place(toast);
  }

  function showReport(note) {
    const toast = document.createElement("a");
    toast.className = "toast toast-report";
    toast.href = note.url;
    const icon = document.createElement("span");
    icon.className = "toast-icon";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = "⚑";
    const text = document.createElement("span");
    text.className = "toast-text";
    const who = document.createElement("strong");
    who.textContent = note.username;
    const where = document.createElement("strong");
    where.textContent = note.where;
    text.append(who, ` reported a ${note.what} in `, where);
    if (note.reason) {
      const reason = document.createElement("span");
      reason.className = "toast-excerpt";
      reason.textContent = note.reason;
      text.append(reason);
    }
    toast.append(icon, text, closeButton(toast));
    place(toast, true); // stays until a moderator dismisses or opens it
  }

  function show(note) {
    if (note.type === "bell") { document.dispatchEvent(new CustomEvent("bell-count", { detail: note.count })); return; }
    if (note.type === "report") { showReport(note); return; }
    if (note.type === "more") { showMore(note.count, "reaction", "to your posts"); return; }
    if (note.type === "more_mentions") { showMore(note.count, "mention", "of you"); return; }
    if (note.type === "mention") { showMention(note); return; }
    if (note.type === "more_messages") { showMore(note.count, "conversation", "with new messages"); return; }
    if (note.type === "message") { showMessage(note); return; }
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
    toast.append(img, text, closeButton(toast));
    place(toast);
  }

  function showMore(count, noun, where) {
    const toast = document.createElement("div");
    toast.className = "toast";
    const text = document.createElement("span");
    text.className = "toast-text";
    text.textContent = `…and ${count} more ${noun}${count === 1 ? "" : "s"} ${where} while you were away.`;
    toast.append(text);
    place(toast);
  }

  function place(toast, sticky) {
    const box = container();
    box.append(toast);
    while (box.children.length > MAX_SHOWN) box.firstElementChild.remove();
    if (sticky) return;
    let timer = setTimeout(() => dismiss(toast), SHOW_MS);
    toast.addEventListener("mouseenter", () => clearTimeout(timer));
    toast.addEventListener("mouseleave", () => { timer = setTimeout(() => dismiss(toast), SHOW_MS / 2); });
  }

  function connect() {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${scheme}://${location.host}${path}`);
    let pinger;
    const sayInView = () => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "view", visible: document.visibilityState === "visible" }));
      }
    };
    socket.addEventListener("open", () => {
      retryDelay = 2000;
      sayInView();
      pinger = setInterval(() => { if (document.visibilityState === "visible") sayInView(); }, VIEW_PING_MS);
    });
    document.addEventListener("visibilitychange", sayInView);
    socket.addEventListener("message", (e) => {
      try { show(JSON.parse(e.data)); } catch (err) { /* ignore bad data */ }
    });
    socket.addEventListener("close", () => {
      clearInterval(pinger);
      document.removeEventListener("visibilitychange", sayInView);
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
      (data.mentions || []).forEach(show);
      if (data.more_mentions) show({ type: "more_mentions", count: data.more_mentions });
      (data.messages || []).forEach(show);
      if (data.more_messages) show({ type: "more_messages", count: data.more_messages });
    } catch (err) { /* ignore bad data */ }
  }

  connect();
})();
