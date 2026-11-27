import shutil
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.chat.models import Emoticon

NOTO = Path(__file__).resolve().parents[1] / "emoticons" / "noto"


class SwapEmoticonsTests(TestCase):
    def setUp(self):
        self.media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.media)
        folder = self.media / "ipb" / "emoticons"
        folder.mkdir(parents=True)
        for name in ("smile.png", "smile@2x.png", "custom.gif"):
            (folder / name).write_bytes(b"old " + name.encode())
        Emoticon.objects.create(code=":)", image="ipb/emoticons/smile.png", ipb_id=1)
        Emoticon.objects.create(code=":squadcrest:", image="ipb/emoticons/custom.gif", ipb_id=2)

    def run_command(self, *args):
        out = StringIO()
        with override_settings(MEDIA_ROOT=str(self.media)):
            call_command("swap_emoticons", *args, stdout=out)
        return out.getvalue()

    def test_dry_run_changes_nothing(self):
        out = self.run_command()
        self.assertIn("Would replace 1 emoticons: :)", out)
        self.assertIn(":squadcrest:", out)
        self.assertEqual((self.media / "ipb/emoticons/smile.png").read_bytes(), b"old smile.png")

    def test_apply_swaps_files_and_keeps_backups(self):
        self.run_command("--apply")
        noto = (NOTO / "1f642.png").read_bytes()
        folder = self.media / "ipb" / "emoticons"
        self.assertEqual((folder / "smile.png").read_bytes(), noto)
        self.assertEqual((folder / "smile@2x.png").read_bytes(), noto)
        self.assertEqual((folder / "custom.gif").read_bytes(), b"old custom.gif")
        backup = self.media / "emoticons-replaced" / "ipb" / "emoticons"
        self.assertEqual((backup / "smile.png").read_bytes(), b"old smile.png")
        self.assertEqual((backup / "smile@2x.png").read_bytes(), b"old smile@2x.png")
        self.assertEqual(Emoticon.objects.get(code=":)").image.name, "emoticons/noto/1f642.png")
        self.assertEqual((self.media / "emoticons/noto/1f642.png").read_bytes(), noto)
        # Running again keeps the first originals, not the Noto copies.
        self.run_command("--apply")
        self.assertEqual((backup / "smile.png").read_bytes(), b"old smile.png")

    def test_add_missing_creates_default_set(self):
        self.run_command("--apply", "--add-missing")
        self.assertTrue(Emoticon.objects.filter(code=":D", image="emoticons/noto/1f600.png").exists())
        self.assertEqual(Emoticon.objects.filter(code=":)").count(), 1)
        self.assertTrue((self.media / "emoticons/noto/1f600.png").is_file())
