import urllib.request

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.spam import DISPOSABLE_FILE

SOURCE = ("https://raw.githubusercontent.com/disposable-email-domains/disposable-email-domains/"
          "main/disposable_email_blocklist.conf")
HEADER = (
    "# Disposable email domains, from https://github.com/disposable-email-domains/disposable-email-domains\n"
    "# (CC0 1.0, public domain). Refresh with: python manage.py update_disposable_domains\n"
)


class Command(BaseCommand):
    help = "Download the latest list of throwaway email domains that sign-up refuses."

    def handle(self, *args, **options):
        try:
            with urllib.request.urlopen(SOURCE, timeout=30) as response:
                text = response.read().decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            raise CommandError(f"Download failed: {exc}") from exc
        domains = sorted({line.strip().lower() for line in text.splitlines()
                          if line.strip() and not line.startswith("#")})
        if len(domains) < 1000:
            raise CommandError(f"Only {len(domains)} domains downloaded; keeping the current list.")
        DISPOSABLE_FILE.write_text(HEADER + "\n".join(domains) + "\n", encoding="utf-8")
        self.stdout.write(f"Saved {len(domains)} domains to {DISPOSABLE_FILE}.")
