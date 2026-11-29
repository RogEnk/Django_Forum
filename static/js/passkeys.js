// Passkeys (WebAuthn): add one on the Passkeys page, sign in with one on the
// sign-in page. Buttons carry data-passkey="register" or "login" and the
// server's URLs; messages go to the nearest [data-passkey-status].
(function () {
  "use strict";

  function toBytes(text) {
    var b64 = text.replace(/-/g, "+").replace(/_/g, "/");
    while (b64.length % 4) b64 += "=";
    var raw = atob(b64), out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out.buffer;
  }

  function toText(buffer) {
    var bytes = new Uint8Array(buffer), raw = "";
    for (var i = 0; i < bytes.length; i++) raw += String.fromCharCode(bytes[i]);
    return btoa(raw).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function csrfToken() {
    var field = document.querySelector("input[name=csrfmiddlewaretoken]");
    return field ? field.value : "";
  }

  function post(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {"Content-Type": "application/json", "X-CSRFToken": csrfToken()},
      body: JSON.stringify(body || {})
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
        return data;
      });
    });
  }

  function credentialJSON(cred) {
    var r = cred.response, response = {clientDataJSON: toText(r.clientDataJSON)};
    if (r.attestationObject) {
      response.attestationObject = toText(r.attestationObject);
      if (r.getTransports) response.transports = r.getTransports();
    } else {
      response.authenticatorData = toText(r.authenticatorData);
      response.signature = toText(r.signature);
      if (r.userHandle) response.userHandle = toText(r.userHandle);
    }
    return {
      id: cred.id, rawId: toText(cred.rawId), type: cred.type, response: response,
      authenticatorAttachment: cred.authenticatorAttachment || null,
      clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {}
    };
  }

  function register(button) {
    var name = button.form && button.form.elements.passkey_name ? button.form.elements.passkey_name.value : "";
    return post(button.dataset.optionsUrl).then(function (options) {
      options.challenge = toBytes(options.challenge);
      options.user.id = toBytes(options.user.id);
      (options.excludeCredentials || []).forEach(function (c) { c.id = toBytes(c.id); });
      return navigator.credentials.create({publicKey: options});
    }).then(function (cred) {
      return post(button.dataset.verifyUrl, {credential: credentialJSON(cred), name: name});
    }).then(function (data) {
      if (button.dataset.doneUrl) window.location.href = button.dataset.doneUrl;
      return "Saved " + data.name + ". You can sign in with it now.";
    });
  }

  function signIn(button) {
    return post(button.dataset.optionsUrl).then(function (options) {
      options.challenge = toBytes(options.challenge);
      (options.allowCredentials || []).forEach(function (c) { c.id = toBytes(c.id); });
      return navigator.credentials.get({publicKey: options});
    }).then(function (cred) {
      return post(button.dataset.verifyUrl, {credential: credentialJSON(cred), next: button.dataset.next || ""});
    }).then(function (data) {
      window.location.href = data.redirect;
      return "Signed in.";
    });
  }

  function statusFor(button) {
    var box = button.closest("form, section, div");
    return (box && box.parentNode.querySelector("[data-passkey-status]")) || document.querySelector("[data-passkey-status]");
  }

  document.querySelectorAll("[data-passkey]").forEach(function (button) {
    if (!window.PublicKeyCredential || !navigator.credentials) {
      button.disabled = true;
      var s = statusFor(button);
      if (s) s.textContent = "This browser doesn't support passkeys" + (window.isSecureContext ? "." : " on a page without HTTPS.");
      return;
    }
    button.hidden = false;
    button.addEventListener("click", function (event) {
      event.preventDefault();
      var status = statusFor(button);
      button.disabled = true;
      if (status) status.textContent = "Follow your browser's prompt…";
      (button.dataset.passkey === "register" ? register(button) : signIn(button)).then(function (message) {
        if (status) status.textContent = message;
      }, function (error) {
        var cancelled = error && (error.name === "NotAllowedError" || error.name === "AbortError");
        if (status) status.textContent = cancelled ? "Cancelled." : error.message;
      }).then(function () { button.disabled = false; });
    });
  });
})();
