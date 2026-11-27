import hashlib

import bcrypt
from django.contrib.auth.hashers import check_password, identify_hasher
from django.test import TestCase

from apps.accounts.models import User


def md5(value):
    return hashlib.md5(value.encode()).hexdigest()


class IPBHasherTests(TestCase):
    def test_bcrypt_hash_written_by_php_verifies(self):
        php_hash = bcrypt.hashpw(b"hunter22", bcrypt.gensalt(rounds=4)).decode()
        php_hash = "$2y$" + php_hash[4:]  # PHP's prefix for the same algorithm
        encoded = f"ipb_bcrypt${php_hash}"
        self.assertEqual(identify_hasher(encoded).algorithm, "ipb_bcrypt")
        self.assertTrue(check_password("hunter22", encoded))
        self.assertFalse(check_password("wrong", encoded))

    def test_bcrypt_accepts_html_escaped_password(self):
        hashed = bcrypt.hashpw(b"a&amp;b", bcrypt.gensalt(rounds=4)).decode()
        self.assertTrue(check_password("a&b", f"ipb_bcrypt${hashed}"))

    def test_legacy_md5_hash_verifies(self):
        salt = "aB3$x"
        encoded = f"ipb_md5${salt}${md5(md5(salt) + md5('secret1'))}"
        self.assertTrue(check_password("secret1", encoded))
        self.assertFalse(check_password("secret2", encoded))

    def test_login_upgrades_hash_to_default(self):
        hashed = bcrypt.hashpw(b"hunter22", bcrypt.gensalt(rounds=4)).decode()
        user = User.objects.create(username="old", password=f"ipb_bcrypt${hashed}")
        self.assertTrue(user.check_password("hunter22"))
        user.refresh_from_db()
        self.assertTrue(user.password.startswith("pbkdf2_sha256$"))
        self.assertTrue(user.check_password("hunter22"))
