// Admin > Optional sections > Downloads: the "Check now" button.
document.addEventListener("DOMContentLoaded", function () {
  const box = document.getElementById("delivery-check");
  if (!box) return;
  const out = document.getElementById("delivery-check-result");
  const say = (ok, html) => { out.innerHTML = (ok === null ? "" : ok ? "&#9989; " : "&#10060; ") + html; };
  const add = (ok, html) => { out.innerHTML += "<br>" + (ok ? "&#9989; " : "&#10060; ") + html; };
  async function probe(url, range) {
    const ctl = new AbortController();
    const r = await fetch(url, {headers: {Range: range}, cache: "no-store", credentials: "same-origin",
                                signal: ctl.signal});
    const headers = {sendfile: r.headers.get("X-Sendfile"), accel: r.headers.get("X-Accel-Redirect")};
    let body = "";
    if (r.status === 200 || r.status === 206) {
      const len = parseInt(r.headers.get("Content-Length") || "0", 10);
      if (len && len <= 64) body = await r.text(); else ctl.abort();
    } else ctl.abort();
    return {status: r.status, headers, body};
  }
  document.getElementById("delivery-check-run").addEventListener("click", async () => {
    const select = document.getElementById("id_send_mode");
    const mode = select ? select.value : "django";
    if (mode === "redirect") { say(false, "Links go straight to the files, so there is nothing to check and no protection."); return; }
    const server = mode === "x-sendfile" ? "Apache" : mode === "x-accel" ? "nginx" : "The forum";
    say(null, "Checking&hellip;");
    try {
      const base = box.dataset.url + "?mode=" + encodeURIComponent(mode);
      const prep = await (await fetch(base + "&step=prepare", {credentials: "same-origin"})).json();
      const r = await probe(base, "bytes=2-5");
      const leftover = r.headers.sendfile || r.headers.accel;
      if (leftover) {
        say(false, mode === "x-sendfile"
          ? "Apache didn't act on the X-Sendfile header, so downloads would come back empty. mod_xsendfile " +
            "isn't installed or loaded, or <code>XSendFile On</code> is missing from this site. Install it " +
            "(Debian/Ubuntu: <code>apt install libapache2-mod-xsendfile</code> and <code>a2enmod xsendfile</code>; " +
            "Rocky/Alma: <code>dnf install mod_xsendfile</code> from EPEL), add the lines below, reload Apache " +
            "and check again. Until then, keep \"The forum sends them\"."
          : "The X-Accel-Redirect header came back to the browser, so nginx isn't in front of the forum " +
            "(or isn't the one answering). Keep \"The forum sends them\", or pick Apache.");
        return;
      }
      if (r.status === 403 || r.status === 404) {
        say(false, mode === "django"
          ? "The forum couldn't read the test file in its media folder (" + r.status + ")."
          : server + " is set up but couldn't send the test file (" + r.status + "): check the forum media " +
            "folder above, the " + (mode === "x-sendfile" ? "XSendFilePath" : "internal location") +
            " lines below, and that the web server may read the folder. Its error log says which.");
        return;
      }
      const expected = prep.token.slice(2, 6);
      if (r.status === 206 && r.body === expected) {
        say(true, mode === "django"
          ? "The forum sends the files. Downloads can resume, but the forum reads the whole file again each " +
            "time; Apache or nginx delivery is better for large files."
          : server + " sends the files, and downloads can resume part-way. You can use this setting.");
      } else if (r.status === 200 && r.body === prep.token) {
        say(mode === "django", server + " sends the files, but can't resume them" +
            (mode === "django" ? " (expected: pick Apache or nginx for that)." : "."));
      } else {
        say(false, "Unexpected answer (" + r.status + "). Downloads may not work this way yet.");
        return;
      }
      if (prep.ipb_item) {
        const i = await probe(base + "&item=" + prep.ipb_item, "bytes=0-0");
        if ((i.status === 206 || i.status === 200) && !i.headers.sendfile && !i.headers.accel) {
          add(true, "Files left in IPB's folder can be sent too.");
        } else {
          add(false, "An imported file in IPB's folder couldn't be sent (" + i.status + "). " +
              (mode === "django" ? "Link ipb-downloads to IPB's folder (see below)."
                                 : "Check the IPB folder line below."));
        }
      }
    } catch (e) {
      say(false, "The check failed: " + e);
    }
  });
});
