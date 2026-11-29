import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

from scripts.web_port import find_free_port


SCRIPT = Path(__file__).resolve().parents[1] / "web_port.py"


class WebPortTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.env_file = Path(self.directory.name) / ".env"
        self.env_file.write_text("POSTGRES_PASSWORD=example", encoding="utf-8")
        self.env = os.environ.copy()
        self.env.pop("WEB_PORT", None)

    def run_script(self, action):
        return subprocess.run(
            [sys.executable, str(SCRIPT), action], cwd=self.directory.name,
            env=self.env, capture_output=True, text=True,
        )

    def test_select_skips_occupied_port_and_persists_it(self):
        first_free = find_free_port()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", first_free))
            result = self.run_script("select")
            self.assertEqual(result.returncode, 0, result.stderr)
            selected = int(result.stdout.strip())
            self.assertGreater(selected, first_free)
        self.assertIn(f"\nWEB_PORT={selected}\n", self.env_file.read_text(encoding="utf-8"))
        self.assertEqual(self.run_script("show").stdout.strip(), str(selected))
        self.assertEqual(self.run_script("select").stdout.strip(), str(selected))

    def test_existing_port_is_preserved_and_environment_is_respected(self):
        self.env_file.write_text('WEB_PORT="8123" # configured\n', encoding="utf-8")
        self.assertEqual(self.run_script("select").stdout.strip(), "8123")
        self.assertEqual(self.env_file.read_text(encoding="utf-8"), 'WEB_PORT="8123" # configured\n')
        self.env["WEB_PORT"] = "9000"
        self.assertEqual(self.run_script("show").stdout.strip(), "9000")
        self.assertNotEqual(self.run_script("select").returncode, 0)
        self.env["WEB_PORT"] = ""
        self.assertEqual(self.run_script("show").stdout.strip(), "8000")

    def test_invalid_or_duplicate_configuration_fails_without_changes(self):
        for contents in ("WEB_PORT=invalid\n", "WEB_PORT=8001\nWEB_PORT=8002\n"):
            self.env_file.write_text(contents, encoding="utf-8")
            for action in ("select", "show"):
                result = self.run_script(action)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("WEB_PORT", result.stderr)
                self.assertEqual(self.env_file.read_text(encoding="utf-8"), contents)


if __name__ == "__main__":
    unittest.main()
