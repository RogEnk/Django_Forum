// Full-screen viewer for gallery images.
//   Click the image: open it over the page, fitted to the screen.
//   Click again (or the size button): switch between fit and actual size.
//   Close with the X button, Esc, a click on the dark background, or Back.
//   Arrow keys or a swipe go to the newer/older image.
// Without JavaScript the link still opens the image file.
(function () {
  "use strict";
  var link = document.querySelector("a[data-viewer]");
  if (!link) return;
  var newer = link.dataset.newer, older = link.dataset.older;
  var overlay, stage, img, sizeBtn, open = false, actual = false;

  function el(tag, cls, attrs) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    for (var k in attrs || {}) e.setAttribute(k, attrs[k]);
    return e;
  }

  function build() {
    overlay = el("div", "viewer", { role: "dialog", "aria-modal": "true", "aria-label": link.dataset.title || "Image" });
    stage = el("div", "viewer-stage");
    img = el("img", "viewer-img", { src: link.href, alt: link.dataset.title || "" });
    stage.appendChild(img);
    var bar = el("div", "viewer-bar");
    sizeBtn = el("button", "viewer-btn", { type: "button" });
    var dl = el("a", "viewer-btn", { href: link.href, download: "" });
    dl.textContent = "Download original";
    var close = el("button", "viewer-btn viewer-close", { type: "button", "aria-label": "Close", title: "Close (Esc)" });
    close.textContent = "✕";
    bar.append(sizeBtn, dl, close);
    overlay.append(stage, bar);
    if (newer) overlay.appendChild(navButton("viewer-prev", "‹", "Newer (←)", newer));
    if (older) overlay.appendChild(navButton("viewer-next", "›", "Older (→)", older));
    document.body.appendChild(overlay);

    close.addEventListener("click", function () { history.back(); });
    sizeBtn.addEventListener("click", function () { setActual(!actual); });
    img.addEventListener("load", updateSizeButton);
    stage.addEventListener("click", function (e) {
      if (dragged) return;
      if (e.target === img) setActual(!actual, e);
      else history.back();
    });
    dragToPan();
    swipe();
  }

  function navButton(cls, text, label, url) {
    var b = el("a", "viewer-nav " + cls, { href: url + "#view", "aria-label": label, title: label });
    b.textContent = text;
    return b;
  }

  function fitsAnyway() {
    return img.naturalWidth <= stage.clientWidth && img.naturalHeight <= stage.clientHeight;
  }

  function updateSizeButton() {
    sizeBtn.hidden = !img.naturalWidth || fitsAnyway();
    sizeBtn.textContent = actual ? "Fit to screen" : "Actual size";
    img.style.cursor = sizeBtn.hidden ? "default" : actual ? "zoom-out" : "zoom-in";
  }

  function setActual(on, clickEvent) {
    if (!img.naturalWidth || fitsAnyway()) { actual = false; updateSizeButton(); return; }
    // Keep the spot that was clicked under the pointer.
    var fx = 0.5, fy = 0.5;
    if (clickEvent && on) {
      var r = img.getBoundingClientRect();
      fx = (clickEvent.clientX - r.left) / r.width;
      fy = (clickEvent.clientY - r.top) / r.height;
    }
    actual = on;
    overlay.classList.toggle("actual", actual);
    if (actual) {
      stage.scrollLeft = img.offsetLeft + fx * img.naturalWidth - (clickEvent ? clickEvent.clientX : stage.clientWidth / 2);
      stage.scrollTop = img.offsetTop + fy * img.naturalHeight - (clickEvent ? clickEvent.clientY : stage.clientHeight / 2);
    }
    updateSizeButton();
  }

  var dragged = false;
  function dragToPan() {
    var startX, startY, left, top, down = false;
    stage.addEventListener("mousedown", function (e) {
      if (!actual || e.button !== 0) return;
      down = true; dragged = false;
      startX = e.clientX; startY = e.clientY; left = stage.scrollLeft; top = stage.scrollTop;
      e.preventDefault();
    });
    window.addEventListener("mousemove", function (e) {
      if (!down) return;
      var dx = e.clientX - startX, dy = e.clientY - startY;
      if (Math.abs(dx) + Math.abs(dy) > 5) { dragged = true; overlay.classList.add("dragging"); }
      stage.scrollLeft = left - dx; stage.scrollTop = top - dy;
    });
    window.addEventListener("mouseup", function () {
      if (!down) return;
      down = false; overlay.classList.remove("dragging");
      setTimeout(function () { dragged = false; }, 0);
    });
  }

  function swipe() {
    var x0, y0;
    stage.addEventListener("touchstart", function (e) {
      if (e.touches.length === 1) { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; } else { x0 = null; }
    }, { passive: true });
    stage.addEventListener("touchend", function (e) {
      if (actual || x0 == null) return;
      var dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0;
      if (Math.abs(dx) > 60 && Math.abs(dx) > 2 * Math.abs(dy)) go(dx > 0 ? newer : older);
    }, { passive: true });
  }

  function go(url) { if (url) location.assign(url + "#view"); }

  function show() {
    if (!overlay) build();
    overlay.hidden = false;
    document.documentElement.classList.add("viewer-open");
    open = true;
    setActual(false);
    overlay.querySelector(".viewer-close").focus();
  }

  function hide() {
    if (!open) return;
    overlay.hidden = true;
    document.documentElement.classList.remove("viewer-open");
    open = false;
    link.focus();
  }

  link.addEventListener("click", function (e) {
    if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return; // new tab still works
    e.preventDefault();
    history.pushState({ viewer: true }, "");
    show();
  });

  // Back closes the viewer instead of leaving the page.
  window.addEventListener("popstate", function () { if (open) hide(); });

  document.addEventListener("keydown", function (e) {
    if (!open) return;
    if (e.key === "Escape") { e.preventDefault(); history.back(); }
    else if (e.key === "ArrowLeft") go(newer);
    else if (e.key === "ArrowRight") go(older);
  });

  window.addEventListener("resize", function () { if (open) setActual(actual); });

  // Arriving from the viewer's newer/older buttons: open straight away, with
  // Back closing it rather than leaving the page.
  if (location.hash === "#view") {
    history.replaceState(null, "", location.pathname + location.search);
    history.pushState({ viewer: true }, "");
    show();
  }
})();
