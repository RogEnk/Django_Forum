// Quote and multi-quote on a topic page. "Quote" puts one post (or just the
// text selected in it) into the reply editor. "+ Multi-quote" collects posts,
// across pages too, and the bar at the bottom quotes them all at once.
(() => {
  const script = document.currentScript;
  const topic = script.dataset.topic;
  const quoteUrl = (pid) => script.dataset.quoteUrl.replace(/\/0\/quote\/$/, `/${pid}/quote/`);
  const storeKey = `djangora-multiquote-${topic}`;

  function loadPicked() {
    try {
      const list = JSON.parse(localStorage.getItem(storeKey) || "[]");
      return Array.isArray(list) ? list.map(Number).filter(Boolean) : [];
    } catch (e) {
      return [];
    }
  }

  function savePicked(list) {
    try {
      if (list.length) localStorage.setItem(storeKey, JSON.stringify(list));
      else localStorage.removeItem(storeKey);
    } catch (e) { /* private window: the picks last until the page changes */ }
  }

  let picked = loadPicked();

  function editor() {
    const textarea = document.querySelector("#reply-form textarea.rich-text");
    return textarea && textarea.quill;
  }

  let lastRange = null;
  function trackEditor() {
    const quill = editor();
    if (!quill) return;
    quill.on("selection-change", (range) => { if (range) lastRange = range; });
    quill.on("text-change", () => { const range = quill.getSelection(); if (range) lastRange = range; });
  }

  async function fetchQuote(pid) {
    const response = await fetch(quoteUrl(pid), { headers: { Accept: "application/json" }, credentials: "same-origin" });
    if (!response.ok) throw new Error(`Quote ${pid}: ${response.status}`);
    return response.json();
  }

  function insert(values) {
    const quill = editor();
    if (!quill || !values.length) return;
    const empty = quill.getLength() <= 1;
    let index = empty ? 0 : lastRange ? lastRange.index : quill.getLength() - 1;
    // Start on a fresh line so the quote doesn't split a sentence.
    const [line, offset] = quill.getLine(index);
    if (line && offset > 0) {
      index += line.length() - offset;
    }
    values.forEach((value) => {
      quill.insertEmbed(index, "ipsquote", value, "user");
      index += 1;
    });
    if (index >= quill.getLength() - 1) quill.insertText(index, "\n", "user");
    document.getElementById("reply").scrollIntoView({ behavior: "smooth", block: "start" });
    quill.setSelection(index, 0, "user");
    lastRange = { index, length: 0 };
  }

  // The text selected inside one post's body, as HTML, or "".
  function selectedHtml(article) {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !selection.rangeCount) return "";
    const body = article.querySelector(".post-body");
    const range = selection.getRangeAt(0);
    if (!body.contains(range.commonAncestorContainer)) return "";
    const holder = document.createElement("div");
    holder.appendChild(range.cloneContents());
    holder.querySelectorAll(".quote-citation, .yt-play").forEach((el) => el.remove());
    if (!holder.textContent.trim() && !holder.querySelector("img")) return "";
    // A selection inside one paragraph comes without its <p>.
    if (!holder.querySelector("p, div, ul, ol, blockquote, pre, h2, h3, h4")) {
      return `<p>${holder.innerHTML}</p>`;
    }
    return holder.innerHTML;
  }

  // Remember the selection as the button is pressed, before anything clears it.
  let pressedSelection = null;
  document.addEventListener("pointerdown", (event) => {
    const button = event.target.closest("[data-quote]");
    pressedSelection = button ? selectedHtml(button.closest("article.post")) : null;
  });

  document.addEventListener("click", async (event) => {
    const quoteButton = event.target.closest("[data-quote]");
    if (quoteButton) {
      const article = quoteButton.closest("article.post");
      const selection = pressedSelection !== null ? pressedSelection : selectedHtml(article);
      pressedSelection = null;
      quoteButton.disabled = true;
      try {
        const value = await fetchQuote(quoteButton.dataset.quote);
        if (selection) value.html = selection;
        insert([value]);
      } catch (e) {
        console.error(e);
      } finally {
        quoteButton.disabled = false;
      }
      return;
    }
    const toggle = event.target.closest("[data-multiquote]");
    if (toggle) {
      const pid = Number(toggle.dataset.multiquote);
      picked = picked.includes(pid) ? picked.filter((p) => p !== pid) : picked.concat(pid);
      savePicked(picked);
      refresh();
      return;
    }
    if (event.target.closest("[data-multiquote-clear]")) {
      picked = [];
      savePicked(picked);
      refresh();
      return;
    }
    const insertButton = event.target.closest("[data-multiquote-insert]");
    if (insertButton) {
      insertButton.disabled = true;
      const pids = [...picked].sort((a, b) => a - b);
      const results = await Promise.allSettled(pids.map(fetchQuote));
      const values = results.filter((r) => r.status === "fulfilled").map((r) => r.value);
      results.filter((r) => r.status === "rejected").forEach((r) => console.error(r.reason));
      insert(values);
      picked = [];
      savePicked(picked);
      insertButton.disabled = false;
      refresh();
    }
  });

  function refresh() {
    document.querySelectorAll("[data-multiquote]").forEach((button) => {
      const on = picked.includes(Number(button.dataset.multiquote));
      button.setAttribute("aria-pressed", on ? "true" : "false");
      button.classList.toggle("on", on);
      button.textContent = on ? "✓ Multi-quote" : "+ Multi-quote";
    });
    const bar = document.getElementById("multiquote-bar");
    if (!bar) return;
    bar.hidden = picked.length === 0;
    bar.querySelector("[data-multiquote-count]").textContent = picked.length;
    bar.querySelector("[data-multiquote-insert]").lastChild.textContent = picked.length === 1 ? " post" : " posts";
  }

  document.addEventListener("DOMContentLoaded", () => {
    trackEditor();
    refresh();
  });
  // Picks made in another tab of the same topic.
  window.addEventListener("storage", (event) => {
    if (event.key === storeKey) {
      picked = loadPicked();
      refresh();
    }
  });
})();
