"""Passkeys, checked end to end with a software authenticator."""

import hashlib
import json
import os

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from django.test import TestCase
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

from apps.accounts.models import Passkey, User

ORIGIN = "http://testserver"
RP_ID = "testserver"


class SoftAuthenticator:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = os.urandom(32)
        self.count = 0

    def _client_data(self, kind, challenge, origin):
        return json.dumps({"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False}).encode()

    def create(self, options, origin=ORIGIN):
        numbers = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})
        auth_data = (hashlib.sha256(options["rp"]["id"].encode()).digest() + bytes([0x45]) + self.count.to_bytes(4, "big")
                     + bytes(16) + len(self.credential_id).to_bytes(2, "big") + self.credential_id + cose)
        cid = bytes_to_base64url(self.credential_id)
        return {
            "id": cid, "rawId": cid, "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(self._client_data("webauthn.create", options["challenge"], origin)),
                "attestationObject": bytes_to_base64url(cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})),
                "transports": ["internal"],
            },
            "clientExtensionResults": {},
        }

    def get(self, options, origin=ORIGIN):
        self.count += 1
        auth_data = hashlib.sha256(options["rpId"].encode()).digest() + bytes([0x05]) + self.count.to_bytes(4, "big")
        client_data = self._client_data("webauthn.get", options["challenge"], origin)
        signature = self.key.sign(auth_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
        cid = bytes_to_base64url(self.credential_id)
        return {
            "id": cid, "rawId": cid, "type": "public-key",
            "response": {"clientDataJSON": bytes_to_base64url(client_data),
                         "authenticatorData": bytes_to_base64url(auth_data),
                         "signature": bytes_to_base64url(signature)},
            "clientExtensionResults": {},
        }


class PasskeyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("Kestrel", "k@example.com", "pw-unused-123")
        self.device = SoftAuthenticator()

    def post(self, url, data=None):
        return self.client.post(url, json.dumps(data or {}), content_type="application/json")

    def register(self, name="My phone"):
        self.client.force_login(self.user)
        options = self.post("/settings/passkeys/register/options/").json()
        self.assertEqual(options["rp"]["id"], RP_ID)
        self.assertEqual(options["authenticatorSelection"]["residentKey"], "required")
        return self.post("/settings/passkeys/register/verify/", {"credential": self.device.create(options), "name": name})

    def test_add_then_sign_in_with_it(self):
        response = self.register()
        self.assertEqual(response.json(), {"ok": True, "name": "My phone"})
        passkey = Passkey.objects.get()
        self.assertEqual((passkey.user, passkey.transports), (self.user, "internal"))
        self.assertEqual(base64url_to_bytes(passkey.credential_id), self.device.credential_id)

        self.client.logout()
        options = self.post("/login/passkey/options/").json()
        response = self.post("/login/passkey/verify/", {"credential": self.device.get(options), "next": "/calendar/"})
        self.assertEqual(response.json(), {"ok": True, "redirect": "/calendar/"})
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)
        passkey.refresh_from_db()
        self.assertEqual(passkey.sign_count, 1)
        self.assertIsNotNone(passkey.last_used_at)

    def test_wrong_origin_is_refused(self):
        self.client.force_login(self.user)
        options = self.post("/settings/passkeys/register/options/").json()
        response = self.post("/settings/passkeys/register/verify/",
                             {"credential": self.device.create(options, origin="https://evil.example")})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Passkey.objects.exists())

    def test_challenge_is_single_use(self):
        self.register()
        self.client.logout()
        options = self.post("/login/passkey/options/").json()
        credential = self.device.get(options)
        self.assertEqual(self.post("/login/passkey/verify/", {"credential": credential}).status_code, 200)
        self.client.logout()
        self.assertEqual(self.post("/login/passkey/verify/", {"credential": credential}).status_code, 400)

    def test_unknown_passkey_and_offsite_next(self):
        self.register()
        self.client.logout()
        options = self.post("/login/passkey/options/").json()
        stranger = SoftAuthenticator()
        self.assertEqual(self.post("/login/passkey/verify/", {"credential": stranger.get(options)}).status_code, 400)
        options = self.post("/login/passkey/options/").json()
        response = self.post("/login/passkey/verify/", {"credential": self.device.get(options), "next": "https://evil.example/"})
        self.assertEqual(response.json()["redirect"], "/")

    def test_inactive_member_cannot_sign_in(self):
        self.register()
        self.client.logout()
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        options = self.post("/login/passkey/options/").json()
        self.assertEqual(self.post("/login/passkey/verify/", {"credential": self.device.get(options)}).status_code, 403)

    def test_page_lists_and_removes_only_own_passkeys(self):
        self.register()
        passkey = Passkey.objects.get()
        self.assertContains(self.client.get("/settings/passkeys/"), "My phone")
        other = User.objects.create_user("Nightjar", "n@example.com", "pw-unused-123")
        self.client.force_login(other)
        self.assertEqual(self.client.post(f"/settings/passkeys/{passkey.pk}/delete/").status_code, 404)
        self.client.force_login(self.user)
        self.client.post(f"/settings/passkeys/{passkey.pk}/delete/")
        self.assertFalse(Passkey.objects.exists())

    def test_sign_in_page_offers_passkeys(self):
        self.assertContains(self.client.get("/login/"), "Sign in with a passkey")
