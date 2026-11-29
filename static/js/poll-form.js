// "Add another question" on the poll form: copies the last question block
// with empty fields and the next number in its field names.
(function () {
  document.querySelectorAll("[data-poll-fields]").forEach(function (box) {
    var list = box.querySelector("[data-poll-questions]");
    var add = box.querySelector("[data-poll-add]");
    var max = parseInt(box.dataset.max, 10) || 10;

    function refresh() {
      add.hidden = list.querySelectorAll("[data-poll-question]").length >= max;
    }

    add.addEventListener("click", function () {
      var blocks = list.querySelectorAll("[data-poll-question]");
      var last = blocks[blocks.length - 1];
      var n = blocks.length;
      var copy = last.cloneNode(true);
      copy.querySelectorAll(".errorlist").forEach(function (e) { e.remove(); });
      copy.querySelectorAll("input, textarea, label").forEach(function (el) {
        ["name", "id", "for"].forEach(function (attr) {
          var value = el.getAttribute(attr);
          if (value) el.setAttribute(attr, value.replace(/q\d+-/, "q" + n + "-"));
        });
        if (el.type === "checkbox") el.checked = false;
        else if (el.tagName !== "LABEL") el.value = "";
      });
      copy.querySelector("[data-poll-number]").textContent = n + 1;
      list.appendChild(copy);
      copy.querySelector("input[type=text]").focus();
      refresh();
    });
    refresh();
  });
})();
