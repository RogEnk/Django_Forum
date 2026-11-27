// Light YouTube player: a thumbnail that turns into the real player on click,
// so pages with many videos load quickly. Works for posts and the chatbox.
document.addEventListener("click", (event) => {
  const link = event.target.closest(".yt-lite a");
  if (!link) return;
  const box = link.parentElement;
  const id = box.dataset.yt;
  if (!/^[A-Za-z0-9_-]{11}$/.test(id || "")) return;
  event.preventDefault();
  const start = parseInt(box.dataset.start, 10) || 0;
  const frame = document.createElement("iframe");
  frame.src = `https://www.youtube-nocookie.com/embed/${id}?autoplay=1${start ? `&start=${start}` : ""}`;
  frame.title = "YouTube video";
  frame.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
  frame.allowFullscreen = true;
  // YouTube refuses to play without knowing which site embeds it.
  frame.referrerPolicy = "strict-origin-when-cross-origin";
  box.replaceChildren(frame);
  box.classList.add("playing");
});

// Theme picker in the footer: apply as soon as a theme is chosen.
document.addEventListener("change", (event) => {
  if (event.target.id === "theme-select") event.target.form.submit();
});
document.querySelectorAll(".theme-picker button").forEach((button) => { button.hidden = true; });

// Reactions on posts: send without reloading the page, then swap in the new bar.
document.addEventListener("submit", function (e) {
  var form = e.target;
  if (!form.classList || !form.classList.contains("react-form") || !window.fetch) return;
  e.preventDefault();
  var data = new FormData(form);
  if (e.submitter && e.submitter.name) data.append(e.submitter.name, e.submitter.value);
  fetch(form.action, { method: "POST", body: data, headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
    .then(function (html) {
      var bar = form.closest(".reactions");
      var holder = document.createElement("div");
      holder.innerHTML = html.trim();
      if (bar && holder.firstElementChild) bar.replaceWith(holder.firstElementChild);
    })
    .catch(function () { form.submit(); });
});

// Message of the day: the refresh button swaps in another quote.
document.addEventListener("click", function (e) {
  var button = e.target.closest && e.target.closest(".motd-refresh");
  if (!button || !window.fetch) return;
  var figure = button.closest(".motd");
  button.disabled = true;
  fetch(button.dataset.url + "?not=" + encodeURIComponent(figure.dataset.motd || ""), { credentials: "same-origin" })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.status === 204 ? "" : r.text(); })
    .then(function (html) {
      if (!html) { button.disabled = false; return; }
      var holder = document.createElement("div");
      holder.innerHTML = html.trim();
      figure.replaceWith(holder.firstElementChild);
    })
    .catch(function () { button.disabled = false; });
});

