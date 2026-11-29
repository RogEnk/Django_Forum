// Moderators tick posts to split them into a new topic or move them to
// another one. Ticks are remembered across the topic's pages for this tab.
(function () {
  "use strict";
  var script = document.currentScript;
  var bar = document.getElementById("select-bar");
  if (!bar || !script) return;
  var key = "selectedPosts:" + script.dataset.topic;
  var field = bar.querySelector("input[name=posts]");
  var count = bar.querySelector("[data-select-count]");

  function load() {
    try { return JSON.parse(sessionStorage.getItem(key) || "[]"); } catch (e) { return []; }
  }
  function save(ids) {
    try { sessionStorage.setItem(key, JSON.stringify(ids)); } catch (e) { /* private mode */ }
  }
  var selected = load();

  function refresh() {
    field.value = selected.join(",");
    count.textContent = selected.length;
    bar.hidden = selected.length === 0;
    document.querySelectorAll("[data-select-post]").forEach(function (box) {
      box.checked = selected.indexOf(box.dataset.selectPost) !== -1;
      box.closest(".post").classList.toggle("selected-post", box.checked);
    });
  }

  document.addEventListener("change", function (event) {
    var box = event.target.closest("[data-select-post]");
    if (!box) return;
    var id = box.dataset.selectPost;
    selected = selected.filter(function (x) { return x !== id; });
    if (box.checked) selected.push(id);
    save(selected);
    refresh();
  });
  bar.querySelector("[data-select-clear]").addEventListener("click", function () {
    selected = [];
    save(selected);
    refresh();
  });
  // Once sent, the choice is made on the next page; start fresh afterwards.
  bar.addEventListener("submit", function () {
    try { sessionStorage.removeItem(key); } catch (e) { /* ignore */ }
  });
  refresh();
})();
