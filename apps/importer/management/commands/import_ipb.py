from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.importer.importer import STEPS, Importer
from apps.importer.source import Source, connect_mysql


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
        parser.add_argument("--prefix", default="", help="IPB table prefix, e.g. ibf_")
        parser.add_argument(
            "--uploads", help="Path to IPB's uploads folder; its files are copied into media/ipb/"
        )
        parser.add_argument(
            "--old-url", action="append", default=[],
            help="The old forum's address, e.g. https://forum.example.com. Links to it in "
                 "posts become links on this site. Can be given more than once.",
        )
        parser.add_argument(
            "--only", nargs="+", choices=STEPS, help="Run only these steps (default: all)"
        )
        parser.add_argument("--batch-size", type=int, default=2000)

    def handle(self, *args, **options):
        if not options["url"]:
            raise CommandError("Set IPB_DATABASE_URL or pass --url.")
        try:
            connection = connect_mysql(options["url"])
        except Exception as exc:  # noqa: BLE001
            raise CommandError(f"Could not connect to the IPB database: {exc}") from exc

        source = Source(connection, prefix=options["prefix"])
        if not source.has_table("core_members"):
            raise CommandError(
                f"No {options['prefix']}core_members table found. Is --prefix right?"
            )
        importer = Importer(
            source,
            log=self.stdout.write,
            batch_size=options["batch_size"],
            old_urls=options["old_url"],
            uploads_dir=options["uploads"],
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
