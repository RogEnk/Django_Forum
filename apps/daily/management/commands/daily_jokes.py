from django.core.management.base import BaseCommand

from apps.daily import services


class Command(BaseCommand):
    help = "Fill the quote and joke of the day list: the Djangora collection, or every joke at icanhazdadjoke.com."

    def add_arguments(self, parser):
        parser.add_argument("--bundled", action="store_true", help="Add back any of Djangora's own jokes and quotes.")
        parser.add_argument("--icanhazdadjoke", action="store_true", help="Copy the jokes at icanhazdadjoke.com.")

    def handle(self, *args, bundled, icanhazdadjoke, **options):
        if not (bundled or icanhazdadjoke):
            self.stderr.write("Say which: --bundled and/or --icanhazdadjoke")
            return
        if bundled:
            self.stdout.write(f"Added {services.load_bundled()} from the Djangora collection")
        if icanhazdadjoke:
            self.stdout.write(f"Added {services.fetch_dad_jokes()} from icanhazdadjoke.com")
