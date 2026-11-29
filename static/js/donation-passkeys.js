(() => {
  const form = document.getElementById("passkey-register");
  const status = document.getElementById("passkey-status");
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;
  const decode = value => {
    const text = value.replace(/-/g, "+").replace(/_/g, "/");
    const binary = atob(text + "=".repeat((4 - text.length % 4) % 4));
    return Uint8Array.from(binary, c => c.charCodeAt(0));
  };
  const encode = value => {
    const binary = Array.from(new Uint8Array(value), byte => String.fromCharCode(byte)).join("");
    return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  };
  async function post(url, data) {
    const response = await fetch(url, {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-CSRFToken": csrf},
      body: JSON.stringify(data),
    });
    if (!response.ok) throw new Error("Passkey request failed. Check your access and try again.");
    return response.json();
  }
  function serialize(credential) {
    const response = credential.response;
    const result = {
      id: credential.id, rawId: encode(credential.rawId), type: credential.type,
      response: {clientDataJSON: encode(response.clientDataJSON)},
    };
    if (response.attestationObject) {
      result.response.attestationObject = encode(response.attestationObject);
      if (response.getTransports) result.response.transports = response.getTransports();
    } else {
      result.response.authenticatorData = encode(response.authenticatorData);
      result.response.signature = encode(response.signature);
      if (response.userHandle) result.response.userHandle = encode(response.userHandle);
    }
    return result;
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    try {
      const options = await post(form.dataset.options, {token: document.getElementById("enrollment-code").value});
      options.challenge = decode(options.challenge);
      options.user.id = decode(options.user.id);
      (options.excludeCredentials || []).forEach(item => { item.id = decode(item.id); });
      const credential = await navigator.credentials.create({publicKey: options});
      await post(form.dataset.finish, serialize(credential));
      window.location.reload();
    } catch (error) {
      status.textContent = error.message || "Passkey registration failed.";
    }
  });
  const verify = document.getElementById("passkey-verify");
  if (verify) verify.addEventListener("click", async () => {
    try {
      const urls = document.getElementById("passkey-urls").dataset;
      const options = await post(urls.options, {});
      options.challenge = decode(options.challenge);
      (options.allowCredentials || []).forEach(item => { item.id = decode(item.id); });
      const credential = await navigator.credentials.get({publicKey: options});
      await post(urls.finish, serialize(credential));
      window.location.reload();
    } catch (error) {
      status.textContent = error.message || "Passkey verification failed.";
    }
  });
})();
