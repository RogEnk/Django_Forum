import shutil
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.accounts.models import MemberGroup, User
from apps.addons import runner
from apps.addons.models import Addon, ImportRun
from apps.downloads.models import Category as DownloadCategory
from apps.downloads.models import File as DownloadFile
from apps.downloads.models import Item
from apps.gallery.models import Category, CategoryPermission, Image
from apps.importer.importer import Importer
from apps.importer.management.commands.import_ipb import Command
from apps.importer.tests import ipb_fixture


def set_addon(key, **fields):
    addon = Addon.objects.get(key=key)
    for name, value in fields.items():
        setattr(addon, name, value)
    addon.full_clean()
    addon.save()
    return addon


class InstalledTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        guests = MemberGroup.objects.create(name="Guests", is_guest_group=True)
        cls.cat = Category.objects.create(name="Screenshots")
        CategoryPermission.objects.create(category=cls.cat, group=guests)
        Image.objects.create(category=cls.cat, title="Spitfire", file="gallery/a.png")
        DownloadCategory.objects.create(name="Skins")

    def test_both_installed_by_default(self):
        page = self.client.get("/")
        self.assertContains(page, 'href="/gallery/"')
        self.assertContains(page, 'href="/files/"')
        self.assertContains(page, "Spitfire")
        self.assertEqual(self.client.get("/gallery/").status_code, 200)
        self.assertEqual(self.client.get("/files/").status_code, 200)

    def test_uninstalled_sections_disappear(self):
        set_addon("gallery", is_enabled=False)
        set_addon("downloads", is_enabled=False)
        page = self.client.get("/")
        self.assertNotContains(page, 'href="/gallery/"')
        self.assertNotContains(page, 'href="/files/"')
        self.assertNotContains(page, "Spitfire")
        self.assertEqual(self.client.get("/gallery/").status_code, 404)
        self.assertEqual(self.client.get(f"/gallery/category/{self.cat.pk}/").status_code, 404)
        self.assertEqual(self.client.get("/files/").status_code, 404)
        # Nothing was deleted.
        self.assertEqual(Image.objects.count(), 1)

    def test_one_without_the_other(self):
        set_addon("downloads", is_enabled=False)
        self.assertEqual(self.client.get("/gallery/").status_code, 200)
        self.assertEqual(self.client.get("/files/").status_code, 404)

    def test_admin_hides_uninstalled_sections(self):
        admin = User.objects.create_superuser("admin", "a@x.com", "x")
        self.client.force_login(admin)
        self.assertContains(self.client.get("/admin/"), "/admin/gallery/")
        set_addon("gallery", is_enabled=False)
        page = self.client.get("/admin/")
        self.assertNotContains(page, "/admin/gallery/")
        self.assertContains(page, "/admin/downloads/")
        self.assertContains(page, "/admin/addons/addon/")


class FolderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cat = Category.objects.create(name="Screenshots")
        cls.imported = Image.objects.create(
            category=cat, title="Old", ipb_id=7, file="ipb/monthly_01/a.jpg", thumbnail="ipb/monthly_01/a.thumb.jpg"
        )
        cls.new = Image.objects.create(category=cat, title="New", file="gallery/2026/11/b.jpg")

    def test_in_place_repoints_imported_files(self):
        addon = set_addon("gallery", file_mode=Addon.IN_PLACE, ipb_folder="/srv/ipb/uploads")
        self.assertEqual(addon.effective_folder, "ipb-gallery")
        self.imported.refresh_from_db()
        self.assertEqual(self.imported.file.name, "ipb-gallery/monthly_01/a.jpg")
        self.assertEqual(self.imported.thumbnail.name, "ipb-gallery/monthly_01/a.thumb.jpg")
        self.new.refresh_from_db()
        self.assertEqual(self.new.file.name, "gallery/2026/11/b.jpg")
        # And back again.
        set_addon("gallery", file_mode=Addon.COPY)
        self.imported.refresh_from_db()
        self.assertEqual(self.imported.file.name, "ipb/monthly_01/a.jpg")

    def test_new_folder_name(self):
        set_addon("gallery", folder="old-gallery")
        self.imported.refresh_from_db()
        self.assertEqual(self.imported.file.name, "old-gallery/monthly_01/a.jpg")

    def test_downloads_repoint(self):
        cat = DownloadCategory.objects.create(name="Skins")
        entry = DownloadFile.objects.create(category=cat, title="Skin")
        item = Item.objects.create(file=entry, ipb_id=3, upload="ipb-downloads/monthly_02/skin.zip")
        set_addon("downloads", folder="files-archive")
        item.refresh_from_db()
        self.assertEqual(item.upload.name, "files-archive/monthly_02/skin.zip")

    def test_validation(self):
        def errors(key, **fields):
            addon = Addon.objects.get(key=key)
            for name, value in fields.items():
                setattr(addon, name, value)
            with self.assertRaises(ValidationError) as caught:
                addon.full_clean()
            return caught.exception.message_dict

        self.assertIn("ipb_folder", errors("gallery", file_mode=Addon.IN_PLACE))
        self.assertIn("ipb_folder", errors("gallery", file_mode=Addon.IN_PLACE, ipb_folder="relative/path"))
        self.assertIn("folder", errors("gallery", folder="gallery"))  # new uploads live there
        self.assertIn("folder", errors("gallery", folder="../etc"))
        self.assertIn("folder", errors("gallery", folder="ipb", file_mode=Addon.IN_PLACE, ipb_folder="/x"))
        self.assertIn("folder", errors("downloads", folder="ipb"))
        self.assertIn("folder", errors("gallery", folder="ipb-downloads"))


class ImportChoicesTests(TestCase):
    def choices(self, addons=None, addon_files=None):
        command = Command(stdout=StringIO())
        return command.addon_choices({"addons": addons, "addon_files": addon_files})

    def test_defaults_import_and_copy_everything(self):
        self.assertEqual(self.choices(), ({"gallery", "pages", "downloads"},) * 2)

    def test_pages_import_can_be_turned_off(self):
        set_addon("pages", migrate=False)
        self.assertEqual(self.choices(), ({"gallery", "downloads"},) * 2)
        # Pages is never "uninstalled".
        self.assertTrue(Addon.enabled("pages"))

    def test_admin_settings_narrow_the_import(self):
        set_addon("gallery", migrate=False)
        set_addon("downloads", file_mode=Addon.IN_PLACE, ipb_folder="/srv/ipb/downloads")
        addons, files = self.choices()
        self.assertEqual(addons, {"pages", "downloads"})
        self.assertEqual(files, {"pages"})
        # The command line can still leave things out.
        self.assertEqual(self.choices(addons=["pages"]), ({"pages"}, {"pages"}))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ImportFolderTests(TestCase):
    def setUp(self):
        self.source = ipb_fixture.build("$2y$10$" + "x" * 53)
        self.uploads = Path(tempfile.mkdtemp())
        for rel in ("monthly_2020_01/orig.40.jpg", "monthly_2020_01/small.40.jpg"):
            (self.uploads / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.uploads / rel).write_bytes(b"x")

    def tearDown(self):
        from django.conf import settings

        shutil.rmtree(self.uploads, ignore_errors=True)
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)

    def test_gallery_in_place_is_not_copied(self):
        from django.conf import settings

        set_addon("gallery", file_mode=Addon.IN_PLACE, ipb_folder="/srv/ipb/uploads")
        importer = Importer(self.source, log=lambda *_: None, addon_files={"pages", "downloads"},
                            uploads_dir=self.uploads)
        importer.run()
        self.assertEqual(Image.objects.get(pk=40).file.name, "ipb-gallery/monthly_2020_01/orig.40.jpg")
        self.assertFalse((Path(settings.MEDIA_ROOT) / "ipb" / "monthly_2020_01/orig.40.jpg").exists())
        self.assertFalse((Path(settings.MEDIA_ROOT) / "ipb-gallery").exists())
        # Files kept in place still count as used, so they aren't archived away.
        self.assertIn("monthly_2020_01/orig.40.jpg", Importer(None).referenced_files())

    def test_gallery_copied_to_its_own_folder(self):
        from django.conf import settings

        set_addon("gallery", folder="ipb-gallery")
        Importer(self.source, log=lambda *_: None, uploads_dir=self.uploads).run()
        self.assertEqual(Image.objects.get(pk=40).file.name, "ipb-gallery/monthly_2020_01/orig.40.jpg")
        self.assertTrue((Path(settings.MEDIA_ROOT) / "ipb-gallery/monthly_2020_01/orig.40.jpg").is_file())
        self.assertFalse((Path(settings.MEDIA_ROOT) / "ipb/monthly_2020_01/orig.40.jpg").exists())

    def test_skip_forum_files(self):
        from django.conf import settings

        Importer(self.source, log=lambda *_: None).run()
        Importer(self.source, log=lambda *_: None, uploads_dir=self.uploads, addons={"gallery"},
                 forum_files=False).run(["files"])
        copied = {p.name for p in Path(settings.MEDIA_ROOT).rglob("*") if p.is_file()}
        self.assertEqual(copied, {"orig.40.jpg", "small.40.jpg"})


class RunnerTests(TestCase):
    def test_plan(self):
        gallery = Addon.objects.get(key="gallery")
        downloads = Addon.objects.get(key="downloads")
        self.assertEqual(runner.plan([gallery, downloads]), (["gallery", "downloads"], ["gallery", "downloads", "files"]))
        downloads.migrate = False
        gallery.file_mode = Addon.IN_PLACE
        self.assertEqual(runner.plan([gallery, downloads]), (["gallery"], ["gallery"]))

    @override_settings(IPB_DATABASE_URL="")
    def test_needs_the_ipb_database(self):
        with self.assertRaisesMessage(runner.CannotStart, "IPB_DATABASE_URL"):
            runner.start(Addon.objects.all())
        self.assertFalse(ImportRun.objects.exists())

    def test_nothing_to_import(self):
        set_addon("gallery", migrate=False)
        with self.assertRaisesMessage(runner.CannotStart, "Import from IPB"):
            runner.start(Addon.objects.filter(key="gallery"))

    @override_settings(IMPORT_LOG_DIR=tempfile.mkdtemp(), IPB_UPLOADS_DIR="/ipb-uploads", IPB_DOWNLOADS_DIR="/ipb-downloads")
    def test_start_runs_the_import_command(self):
        admin = User.objects.create_superuser("admin", "a@x.com", "x")
        child = mock.Mock(pid=4321)
        with mock.patch.object(runner, "check_ipb_database"), \
                mock.patch.object(runner.subprocess, "Popen", return_value=child) as popen, \
                mock.patch.dict("os.environ", {"IPB_PREFIX": "ipb_", "OLD_URLS": "https://old.example.com"}):
            run = runner.start(Addon.objects.filter(key__in=["gallery", "downloads"]), admin)
            command = popen.call_args.args[0]
            self.assertEqual(command[2:], [
                "import_ipb", "--only", "downloads", "gallery", "files", "--addons", "downloads", "gallery",
                "--run-id", str(run.pk), "--skip-forum-files", "--uploads", "/ipb-uploads",
                "--downloads", "/ipb-downloads", "--prefix", "ipb_", "--old-url", "https://old.example.com",
            ])
            self.assertEqual(run.pid, 4321)
            # Only one at a time.
            with mock.patch.object(runner, "_alive", return_value=True):
                with self.assertRaisesMessage(runner.CannotStart, "already running"):
                    runner.start(Addon.objects.all(), admin)
            # A run whose process has gone is marked as failed.
            with mock.patch.object(runner, "_alive", return_value=False):
                self.assertIsNone(runner.running())
            run.refresh_from_db()
            self.assertEqual(run.status, ImportRun.FAILED)

    @override_settings(IMPORT_LOG_DIR=tempfile.mkdtemp(), IPB_UPLOADS_DIR="/ipb-uploads")
    def test_pages_import_copies_forum_files_too(self):
        with mock.patch.object(runner, "check_ipb_database"), \
                mock.patch.object(runner.subprocess, "Popen", return_value=mock.Mock(pid=1)) as popen:
            runner.start(Addon.objects.filter(key="pages"))
        command = popen.call_args.args[0]
        self.assertEqual(command[3:7], ["--only", "pages", "files", "--addons"])
        self.assertNotIn("--skip-forum-files", command)

    @override_settings(IMPORT_LOG_DIR=tempfile.mkdtemp(), IPB_DATABASE_URL="")
    def test_command_records_the_outcome(self):
        run = ImportRun.objects.create(steps="gallery")
        Path(run.log_path).write_text("Started\n")
        call_command("import_ipb", run_id=run.pk, stdout=open(run.log_path, "a"))
        run.refresh_from_db()
        self.assertEqual(run.status, ImportRun.FAILED)
        self.assertIn("Set IPB_DATABASE_URL", run.log)
        self.assertIsNotNone(run.finished_at)


class AdminTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("admin", "a@x.com", "x"))

    def test_pages(self):
        self.assertContains(self.client.get("/admin/addons/addon/"), "Gallery")
        gallery = Addon.objects.get(key="gallery")
        page = self.client.get(f"/admin/addons/addon/{gallery.pk}/change/")
        self.assertContains(page, "./scripts/import.sh gallery files")

    def test_pages_has_only_the_import_switch(self):
        pages = Addon.objects.get(key="pages")
        page = self.client.get(f"/admin/addons/addon/{pages.pk}/change/")
        self.assertContains(page, 'name="migrate"')
        self.assertNotContains(page, 'name="is_enabled"')
        self.assertNotContains(page, 'name="file_mode"')
        self.assertContains(page, "./scripts/import.sh pages files")
        response = self.client.post(f"/admin/addons/addon/{pages.pk}/change/", {"_save": "1"})
        self.assertEqual(response.status_code, 302)
        pages.refresh_from_db()
        self.assertFalse(pages.migrate)

    def test_in_place_shows_web_server_lines(self):
        gallery = Addon.objects.get(key="gallery")
        response = self.client.post(f"/admin/addons/addon/{gallery.pk}/change/", {
            "is_enabled": "on", "migrate": "on", "file_mode": Addon.IN_PLACE, "folder": "",
            "ipb_folder": "/srv/ipb/uploads", "_continue": "1",
        })
        self.assertEqual(response.status_code, 302)
        page = self.client.get(f"/admin/addons/addon/{gallery.pk}/change/")
        self.assertContains(page, "Alias /media/ipb-gallery/ /srv/ipb/uploads/")
        self.assertContains(page, "&lt;Directory /srv/&gt;\n    AllowOverride None")

    def test_downloads_shows_protection_lines(self):
        downloads = Addon.objects.get(key="downloads")
        self.client.post(f"/admin/addons/addon/{downloads.pk}/change/", {
            "is_enabled": "on", "migrate": "on", "file_mode": Addon.IN_PLACE, "folder": "",
            "ipb_folder": "/srv/ipb/downloads", "send_mode": Addon.SEND_DJANGO, "server_media_root": "",
            "_continue": "1",
        })
        page = self.client.get(f"/admin/addons/addon/{downloads.pk}/change/")
        self.assertContains(page, "&lt;LocationMatch &quot;^(/media/downloads/files/|/media/ipb-downloads/(?!")
        self.assertContains(page, "ln -s /srv/ipb/downloads ipb-downloads")
        self.assertContains(page, "slower for large files")
        self.assertContains(page, "Check now")
        Addon.objects.filter(pk=downloads.pk).update(send_mode=Addon.SEND_X_SENDFILE,
                                                     server_media_root="/srv/forum/media")
        page = self.client.get(f"/admin/addons/addon/{downloads.pk}/change/")
        self.assertContains(page, "XSendFilePath /srv/forum/media/downloads/files/\nXSendFilePath /srv/ipb/downloads/")
        self.assertContains(page, "apt install libapache2-mod-xsendfile")
        Addon.objects.filter(pk=downloads.pk).update(send_mode=Addon.SEND_X_ACCEL)
        page = self.client.get(f"/admin/addons/addon/{downloads.pk}/change/")
        self.assertContains(page, "location /protected-files/ipb/ { internal; alias /srv/ipb/downloads/; }")
        self.assertContains(page, "location ^~ /media/downloads/files/ { deny all; }")
        Addon.objects.filter(pk=downloads.pk).update(send_mode=Addon.SEND_REDIRECT)
        page = self.client.get(f"/admin/addons/addon/{downloads.pk}/change/")
        self.assertContains(page, "Download permissions are not enforced")

    def test_import_action_reports_problems(self):
        with override_settings(IPB_DATABASE_URL=""):
            response = self.client.post("/admin/addons/addon/", {
                "action": "import_now", "_selected_action": [a.pk for a in Addon.objects.all()],
            }, follow=True)
        self.assertContains(response, "IPB_DATABASE_URL")
