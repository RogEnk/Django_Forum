import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.importer.importer import ADDONS, Importer


class Command(BaseCommand):
    help = (
        "List the files in IPB's uploads folder that the imported site uses, or the "
        "ones it doesn't, one path per line relative to the uploads folder. Use it to "
        "archive or move the unused files, e.g. with tar -T or rsync --files-from."
    )

    def add_arguments(self, parser):
        parser.add_argument("--uploads", required=True, help="Path to IPB's uploads folder")
        parser.add_argument(
            "--addon-files", nargs="*", choices=ADDONS, default=None, metavar="ADDON",
            help="Add-ons whose files count as used (default: all)",
        )
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--used", action="store_true", help="Files the site uses")
        group.add_argument("--unused", action="store_true", help="Every other file in the folder")

    def handle(self, *args, **options):
        uploads = Path(options["uploads"])
        if not uploads.is_dir():
            raise CommandError(f"Uploads folder not found: {uploads}")
        importer = Importer(None, log=lambda *_: None, addon_files=options["addon_files"])
        used = importer.referenced_files()
        if "downloads" in importer.addon_files:
            # Downloads screenshots are often kept in the uploads folder.
            used |= importer.referenced_download_files()
        if options["used"]:
            for rel in sorted(used):
                if (uploads / rel).is_file():
                    self.stdout.write(rel)
            return
        for root, dirs, files in os.walk(uploads, followlinks=True):
            dirs.sort()
            for name in sorted(files):
                rel = (Path(root) / name).relative_to(uploads).as_posix()
                if rel not in used:
                    self.stdout.write(rel)
