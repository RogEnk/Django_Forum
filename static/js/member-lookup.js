// Suggests member names while typing in a "names, separated by commas" box
// (any input with data-member-lookup="<lookup url>"). Picking a name finishes
// the one being typed and adds ", " so the next can follow. With
// data-member-lookup-open, it's a single-name search box instead: picking a
// name opens that member's profile, and Enter alone still submits the form.
(function () {
  "use strict";
  var DELAY = 150;
  var counter = 0;

  function setup(input) {
    var url = input.dataset.memberLookup;
    var opens = "memberLookupOpen" in input.dataset;
    var id = "member-lookup-" + (++counter);
    var wrap = document.createElement("div");
    wrap.className = "member-lookup";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    var list = document.createElement("ul");
    list.className = "member-lookup-list";
    list.id = id;
    list.setAttribute("role", "listbox");
    list.hidden = true;
    wrap.appendChild(list);
    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", id);
    input.setAttribute("aria-expanded", "false");

    var timer = null, active = -1, names = [], urls = [], asked = 0;

    // The name being typed: everything after the last comma before the caret.
    function current() {
      var upto = input.value.slice(0, input.selectionStart);
      var start = upto.lastIndexOf(",") + 1;
      return { start: start, text: upto.slice(start).trim() };
    }
    function chosen() {
      return input.value.split(",").map(function (n) { return n.trim().toLowerCase(); });
    }

    function close() {
      list.hidden = true;
      list.innerHTML = "";
      names = [];
      active = -1;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }

    function highlight(index) {
      var items = list.children;
      if (!items.length) return;
      active = (index + items.length) % items.length;
      for (var i = 0; i < items.length; i++) items[i].setAttribute("aria-selected", i === active ? "true" : "false");
      input.setAttribute("aria-activedescendant", items[active].id);
      items[active].scrollIntoView({ block: "nearest" });
    }

    function pick(name) {
      if (opens) {
        var to = urls[names.indexOf(name)];
        if (to) { close(); window.location.href = to; return; }
      }
      var part = current();
      var end = input.value.indexOf(",", input.selectionStart);
      var after = end === -1 ? "" : input.value.slice(end + 1).replace(/^\s*/, "");
      var before = input.value.slice(0, part.start);
      if (before && !/\s$/.test(before)) before += " ";
      var value = before + name + ", ";
      input.value = value + after;
      input.setSelectionRange(value.length, value.length);
      close();
      input.focus();
    }

    function show(members) {
      var taken = chosen();
      members = members.filter(function (m) { return taken.indexOf(m.name.toLowerCase()) === -1 || m.name.toLowerCase() === current().text.toLowerCase(); });
      list.innerHTML = "";
      names = members.map(function (m) { return m.name; });
      urls = members.map(function (m) { return m.url; });
      if (!members.length) return close();
      members.forEach(function (m, i) {
        var li = document.createElement("li");
        li.id = id + "-" + i;
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", "false");
        var img = document.createElement("img");
        img.src = m.avatar;
        img.alt = "";
        img.className = "avatar";
        var span = document.createElement("span");
        span.textContent = m.name;
        li.appendChild(img);
        li.appendChild(span);
        // mousedown, so the box keeps focus and the pick lands before blur closes the list
        li.addEventListener("mousedown", function (event) { event.preventDefault(); pick(m.name); });
        list.appendChild(li);
      });
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      if (!opens) highlight(0);
    }

    function lookup() {
      var text = current().text;
      if (!text) return close();
      var ask = ++asked;
      fetch(url + "?q=" + encodeURIComponent(text), { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) { return r.ok ? r.json() : { members: [] }; })
        .then(function (data) { if (ask === asked) show(data.members || []); })
        .catch(close);
    }

    input.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(lookup, DELAY);
    });
    input.addEventListener("keydown", function (event) {
      if (list.hidden) return;
      if (event.key === "ArrowDown") { event.preventDefault(); highlight(active + 1); }
      else if (event.key === "ArrowUp") { event.preventDefault(); highlight(active - 1); }
      else if ((event.key === "Enter" || event.key === "Tab") && active >= 0) { event.preventDefault(); pick(names[active]); }
      else if (event.key === "Escape") { event.preventDefault(); close(); }
    });
    input.addEventListener("blur", function () { setTimeout(close, 100); });
  }

  document.querySelectorAll("input[data-member-lookup]").forEach(setup);
})();
