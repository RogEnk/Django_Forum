// @mentions: typing @ and the start of a name suggests members. In the rich
// text editor the pick becomes a link to the member's profile; in a plain box
// (the chatbox) it becomes the text "@Name", which the chat shows as a link.
//
// Loaded with data-lookup="<lookup url>". Plain inputs opt in with
// data-mentions; editor.js hands each editor over with attachQuill().
(function () {
  "use strict";
  if (window.DjangoraMentions) return;
  var script = document.currentScript;
  var URL = script && script.dataset.lookup;
  var DELAY = 150;
  // "@" at the start or after a space or bracket, then up to 25 characters
  // (names can hold spaces) up to the caret.
  var TYPED_RE = /(?:^|[\s(\[])@([^@\n]{1,25})$/;
  var counter = 0;

  function Picker(onPick) {
    var id = "mention-list-" + (++counter);
    var list = document.createElement("ul");
    list.className = "member-lookup-list mention-list";
    list.id = id;
    list.setAttribute("role", "listbox");
    list.hidden = true;
    document.body.appendChild(list);
    var members = [], active = -1;

    function highlight(index) {
      var items = list.children;
      if (!items.length) return;
      active = (index + items.length) % items.length;
      for (var i = 0; i < items.length; i++) items[i].setAttribute("aria-selected", i === active ? "true" : "false");
      items[active].scrollIntoView({ block: "nearest" });
    }

    return {
      id: id,
      isOpen: function () { return !list.hidden; },
      close: function () { list.hidden = true; list.innerHTML = ""; members = []; active = -1; },
      // Shows the names under the point { left, top } (page coordinates).
      show: function (found, at) {
        list.innerHTML = "";
        members = found;
        if (!found.length) return this.close();
        found.forEach(function (m, i) {
          var li = document.createElement("li");
          li.id = id + "-" + i;
          li.setAttribute("role", "option");
          var img = document.createElement("img");
          img.src = m.avatar;
          img.alt = "";
          img.className = "avatar";
          var span = document.createElement("span");
          span.textContent = m.name;
          li.appendChild(img);
          li.appendChild(span);
          // mousedown, so the box keeps focus and the pick lands before blur closes the list
          li.addEventListener("mousedown", function (event) { event.preventDefault(); onPick(m); });
          list.appendChild(li);
        });
        list.hidden = false;
        var width = list.offsetWidth;
        var maxLeft = window.scrollX + document.documentElement.clientWidth - width - 8;
        list.style.left = Math.max(window.scrollX + 8, Math.min(at.left, maxLeft)) + "px";
        list.style.top = at.top + "px";
        highlight(0);
      },
      // Arrow keys, Enter/Tab and Escape while the list is open. True when handled.
      key: function (event) {
        if (list.hidden) return false;
        if (event.key === "ArrowDown") highlight(active + 1);
        else if (event.key === "ArrowUp") highlight(active - 1);
        else if ((event.key === "Enter" || event.key === "Tab") && active >= 0) onPick(members[active]);
        else if (event.key === "Escape") this.close();
        else return false;
        event.preventDefault();
        event.stopImmediatePropagation();
        return true;
      },
    };
  }

  // Calls back with the members whose names start with `typed`, newest ask only.
  function Lookup() {
    var timer = null, asked = 0;
    return function (typed, done) {
      clearTimeout(timer);
      var ask = ++asked;
      if (!typed || !URL) { done([]); return; }
      timer = setTimeout(function () {
        fetch(URL + "?q=" + encodeURIComponent(typed), { credentials: "same-origin", headers: { Accept: "application/json" } })
          .then(function (r) { return r.ok ? r.json() : { members: [] }; })
          .then(function (data) { if (ask === asked) done(data.members || []); })
          .catch(function () { if (ask === asked) done([]); });
      }, DELAY);
    };
  }

  function attachInput(input) {
    if (input.dataset.mentionsReady) return;
    input.dataset.mentionsReady = "1";
    var lookup = Lookup();
    var start = -1;
    var picker = Picker(function (member) {
      var caret = input.selectionStart;
      var before = input.value.slice(0, start) + "@" + member.name + " ";
      input.value = before + input.value.slice(caret).replace(/^ /, "");
      input.setSelectionRange(before.length, before.length);
      picker.close();
      input.focus();
    });
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", picker.id);

    input.addEventListener("input", function () {
      var match = TYPED_RE.exec(input.value.slice(0, input.selectionStart));
      if (!match) { lookup("", function () {}); picker.close(); return; }
      start = input.selectionStart - match[1].length - 1;
      lookup(match[1], function (found) {
        var rect = input.getBoundingClientRect();
        picker.show(found, { left: rect.left + window.scrollX, top: rect.bottom + window.scrollY + 2 });
      });
    });
    input.addEventListener("keydown", function (event) { picker.key(event); });
    input.addEventListener("blur", function () { setTimeout(picker.close.bind(picker), 100); });
  }

  function attachQuill(quill) {
    var lookup = Lookup();
    var start = -1;
    var picker = Picker(function (member) {
      var range = quill.getSelection(true);
      var text = "@" + member.name;
      quill.deleteText(start, range.index - start, "user");
      quill.insertText(start, text, { link: member.url }, "user");
      quill.insertText(start + text.length, " ", { link: false }, "user");
      quill.setSelection(start + text.length + 1, 0, "user");
      picker.close();
    });

    function check() {
      var range = quill.getSelection();
      if (!range || range.length) { picker.close(); return; }
      var line = quill.getLine(range.index);
      var offset = line[0] ? line[1] : 0;
      var lineText = quill.getText(range.index - offset, offset);
      var match = TYPED_RE.exec(lineText);
      // Not inside a link already, so editing an existing mention leaves it be.
      if (!match || quill.getFormat(range.index - 1, 1).link) { lookup("", function () {}); picker.close(); return; }
      start = range.index - match[1].length - 1;
      lookup(match[1], function (found) {
        var caret = quill.getBounds(range.index);
        var box = quill.container.getBoundingClientRect();
        picker.show(found, { left: box.left + caret.left + window.scrollX, top: box.top + caret.bottom + window.scrollY + 4 });
      });
    }

    quill.on("text-change", function (delta, old, source) { if (source === "user") check(); });
    quill.on("selection-change", function (range) { if (!range) setTimeout(picker.close.bind(picker), 100); });
    // Capture on the container, so the list gets the keys before the editor does.
    quill.container.addEventListener("keydown", function (event) { picker.key(event); }, true);
  }

  window.DjangoraMentions = { attachInput: attachInput, attachQuill: attachQuill };
  function ready() { document.querySelectorAll("input[data-mentions], textarea[data-mentions]").forEach(attachInput); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready);
  else ready();
})();
