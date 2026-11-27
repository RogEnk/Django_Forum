"""Password hashers that verify passwords imported from Invision Power Board.

IPB 4 stores a bcrypt hash in ``core_members.members_pass_hash``. Members who
have not logged in since IPB 3 may still have the older salted MD5 scheme,
``md5(md5(salt) + md5(password))``. The importer stores these as:

* ``ipb_bcrypt$<bcrypt hash>``
* ``ipb_md5$<salt>$<md5 hash>``

Neither hasher is used to create new hashes. Django re-hashes the password
with the default hasher the first time a member logs in successfully.
"""

import hashlib
import html

import bcrypt
from django.contrib.auth.hashers import BasePasswordHasher, mask_hash
from django.utils.crypto import constant_time_compare


def _candidates(password):
    """IPB HTML-escapes some characters in submitted passwords before hashing."""
    yield password
    escaped = html.escape(password, quote=True).replace("&#x27;", "&#039;")
    if escaped != password:
        yield escaped


class IPBBcryptPasswordHasher(BasePasswordHasher):
    algorithm = "ipb_bcrypt"

    def encode(self, password, salt):
        raise NotImplementedError("IPB hashes are imported, never created.")

    def decode(self, encoded):
        algorithm, hashed = encoded.split("$", 1)
        assert algorithm == self.algorithm
        return {"algorithm": algorithm, "hash": hashed, "salt": hashed[7:29]}

    def verify(self, password, encoded):
        hashed = self.decode(encoded)["hash"].encode()
        # PHP writes $2y$; the bcrypt library expects $2b$ (same algorithm).
        if hashed.startswith(b"$2y$"):
            hashed = b"$2b$" + hashed[4:]
        for candidate in _candidates(password):
            try:
                if bcrypt.checkpw(candidate.encode(), hashed):
                    return True
            except ValueError:
                return False
        return False

    def safe_summary(self, encoded):
        decoded = self.decode(encoded)
        return {"algorithm": decoded["algorithm"], "hash": mask_hash(decoded["hash"])}

    def must_update(self, encoded):
        return True

    def harden_runtime(self, password, encoded):
        pass


class IPBLegacyMD5PasswordHasher(BasePasswordHasher):
    algorithm = "ipb_md5"

    def encode(self, password, salt):
        raise NotImplementedError("IPB hashes are imported, never created.")

    def decode(self, encoded):
        # IPB 3 salts may themselves contain "$"; the MD5 hex digest never does.
        algorithm, rest = encoded.split("$", 1)
        salt, hashed = rest.rsplit("$", 1)
        assert algorithm == self.algorithm
        return {"algorithm": algorithm, "salt": salt, "hash": hashed}

    @staticmethod
    def _md5(value):
        return hashlib.md5(value.encode()).hexdigest()

    def verify(self, password, encoded):
        decoded = self.decode(encoded)
        for candidate in _candidates(password):
            computed = self._md5(self._md5(decoded["salt"]) + self._md5(candidate))
            if constant_time_compare(computed, decoded["hash"]):
                return True
        return False

    def safe_summary(self, encoded):
        decoded = self.decode(encoded)
        return {
            "algorithm": decoded["algorithm"],
            "salt": mask_hash(decoded["salt"]),
            "hash": mask_hash(decoded["hash"]),
        }

    def must_update(self, encoded):
        return True

    def harden_runtime(self, password, encoded):
        pass
