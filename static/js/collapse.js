// Remembers which forum index categories are folded away. The server renders
// them closed on the next visit, for members on any device.
(function () {
  var form = document.getElementById("collapse-form");
  if (!form) return;
  document.querySelectorAll("details.category[data-forum]").forEach(function (details) {
    var wasOpen = details.open;
    details.addEventListener("toggle", function () {
      // Some browsers fire "toggle" for categories rendered open; only save real changes.
      if (details.open === wasOpen) return;
      wasOpen = details.open;
      var data = new FormData(form);
      data.set("forum", details.dataset.forum);
      data.set("collapsed", details.open ? "0" : "1");
      fetch(form.action, {
        method: "POST",
        body: data,
        headers: { "X-Requested-With": "fetch" },
        credentials: "same-origin",
      }).catch(function () {});
    });
  });
})();
