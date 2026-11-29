import argparse
import traceback

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.addons.models import Addon, ImportRun
from apps.importer.importer import ADDONS, STEPS, Importer
from apps.importer.source import Source, connect_mysql
from apps.pages import site_settings


class Command(BaseCommand):
    help = (
        "Import members, groups, forums, topics, posts, attachments and private "
        "messages from an Invision Power Board 4 MySQL database. Safe to re-run."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--url", default=settings.IPB_DATABASE_URL,
            help="mysql://user:pass@host:3306/dbname (default: IPB_DATABASE_URL)",
        )
        parser.add_argument(
            "--prefix", help="IPB table prefix, e.g. ibf_ (default: the admin's Site settings, or IPB_PREFIX)"
        )
        parser.add_argument(
            "--uploads", help="Path to IPB's uploads folder; its files are copied into media/ipb/"
        )
        parser.add_argument(
            "--downloads",
            help="Path to IPB's downloads folder (Downloads add-on); its files are copied into "
                 "media/ipb-downloads/. Screenshots are also looked for in --uploads.",
        )
        parser.add_argument(
            "--old-url", action="append", default=[],
            help="The old forum's address, e.g. https://forum.example.com. Links to it in "
                 "posts become links on this site. Can be given more than once "
                 "(default: the admin's Site settings, or OLD_URLS).",
        )
        parser.add_argument(
            "--only", nargs="+", choices=STEPS, help="Run only these steps (default: all)"
        )
        parser.add_argument(
            "--addons", nargs="*", choices=ADDONS, default=None, metavar="ADDON",
            help=f"IPB add-on apps to import: {' '.join(ADDONS)} (default: all; an add-on "
                 "whose tables aren't in the dump is skipped anyway). Give none to skip all.",
        )
        parser.add_argument(
            "--addon-files", nargs="*", choices=ADDONS, default=None, metavar="ADDON",
            help="Add-ons whose files the files step copies (default: the same as --addons). "
                 "Give none to copy only forum files.",
        )
        parser.add_argument(
            "--skip-forum-files", action="store_true",
            help="With the files step: copy only the add-ons' files, not the forum's own.",
        )
        parser.add_argument("--run-id", type=int, help=argparse.SUPPRESS)
        parser.add_argument("--batch-size", type=int, default=2000)

    def handle(self, *args, **options):
        run_id = options["run_id"]
        if not run_id:
            return self.import_ipb(options)
        # Started from the admin: record how it went.
        status = ImportRun.DONE
        try:
            self.import_ipb(options)
        except BaseException as exc:  # noqa: BLE001
            status = ImportRun.FAILED
            self.stdout.write(self.style.ERROR(f"\nThe import stopped: {exc}"))
            if not isinstance(exc, CommandError):
                self.stdout.write("".join(traceback.format_exception(exc)))
        else:
            self.stdout.write(self.style.SUCCESS("\nDone."))
        self.stdout.flush()
        run = ImportRun.objects.get(pk=run_id)
        run.log = run.current_log()
        run.status = status
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "finished_at", "log"])

    def addon_choices(self, options):
        """Add-ons to import and to copy files for: the command line, narrowed by the admin settings."""
        addons = set(ADDONS if options["addons"] is None else options["addons"])
        files = set(addons) if options["addon_files"] is None else set(options["addon_files"]) & addons
        for key, _ in Addon.KEYS:
            addon = Addon.get(key)
            if key in addons and not addon.migrate:
                addons.discard(key)
                self.stdout.write(f"{addon}: not importing (\"Import from IPB\" is off under Optional sections in the admin)")
            if key in files and (key not in addons or addon.in_place):
                files.discard(key)
                if key in addons:
                    self.stdout.write(f"{addon}: files stay in IPB's folder (set under Optional sections in the admin)")
        return addons, files

    def import_ipb(self, options):
        if not options["url"]:
            raise CommandError("Set IPB_DATABASE_URL or pass --url.")
        try:
            connection = connect_mysql(options["url"])
        except Exception as exc:  # noqa: BLE001
            raise CommandError(f"Could not connect to the IPB database: {exc}") from exc

        site = site_settings.get()
        prefix = site.IPB_PREFIX if options["prefix"] is None else options["prefix"]
        source = Source(connection, prefix=prefix)
        if not source.has_table("core_members"):
            raise CommandError(f"No {prefix}core_members table found. Is --prefix right?")
        addons, addon_files = self.addon_choices(options)
        importer = Importer(
            source,
            log=self.log,
            batch_size=options["batch_size"],
            old_urls=options["old_url"] or site.OLD_URLS,
            uploads_dir=options["uploads"],
            addons=addons,
            addon_files=addon_files,
            downloads_dir=options["downloads"],
            forum_files=not options["skip_forum_files"],
        )
        importer.run(options["only"] or STEPS)

        self.stdout.write("\nIPB rows vs imported rows:")
        for name, expected, actual in importer.verify():
            style = self.style.SUCCESS if expected == actual else self.style.WARNING
            self.stdout.write(style(f"  {name:<18} {expected:>8} {actual:>8}"))
        self.stdout.write(
            "Differences are expected for moved-topic links and posts in deleted topics."
        )
        connection.close()

    def log(self, line):
        self.stdout.write(line)
        self.stdout.flush()
