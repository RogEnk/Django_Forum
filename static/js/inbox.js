// Inbox menu: "tick all" box, and a confirmation pop-up before deleting.
(function () {
  "use strict";
  var form = document.querySelector(".inbox-form");
  if (!form) return;
  var all = form.querySelector(".pick-all");
  var boxes = form.querySelectorAll('input[name="selected"]');

  function sync() {
    var ticked = 0;
    boxes.forEach(function (box) { if (box.checked) ticked++; });
    if (all) {
      all.checked = ticked > 0 && ticked === boxes.length;
      all.indeterminate = ticked > 0 && ticked < boxes.length;
    }
  }
  if (all) {
    all.addEventListener("change", function () {
      boxes.forEach(function (box) { box.checked = all.checked; });
    });
  }
  boxes.forEach(function (box) { box.addEventListener("change", sync); });

  form.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-confirm]");
    if (!button) return;
    if (button.value === "delete" && !form.querySelector('input[name="selected"]:checked')) return;
    if (!window.confirm(button.dataset.confirm)) event.preventDefault();
  });
})();
