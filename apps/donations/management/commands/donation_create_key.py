import os

from cryptography.fernet import Fernet
from django.core.management.base import BaseCommand, CommandError

from apps.donations.secrets import key_path


class Command(BaseCommand):
    help = "Create the donations credential encryption key once."

    def handle(self, *args, **options):
        path = key_path()
        if not path.parent.is_dir():
            raise CommandError("Create the protected data/secrets directory first.")
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise CommandError("The key already exists; it must not be replaced.") from exc
        except OSError as exc:
            raise CommandError("Unable to create the donations encryption key.") from exc
        with os.fdopen(fd, "wb") as file:
            file.write(Fernet.generate_key())
        self.stdout.write("Donations encryption key created. Back it up separately from the database.")
