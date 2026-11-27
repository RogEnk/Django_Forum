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
