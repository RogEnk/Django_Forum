from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.donations import history
from apps.donations.models import DonationSettings
from apps.donations.paypal import PayPal, PayPalError


def _day(value):
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CommandError(f"Not a date (YYYY-MM-DD): {value}") from exc


class Command(BaseCommand):
    help = (
        "Import donations from the PayPal account's transaction history (one-time and "
        "subscription payments, refunds and reversals). Shows what it found; add --apply to save."
    )

    def add_arguments(self, parser):
        parser.add_argument("--since", type=_day, help="First day, YYYY-MM-DD (default: 1 January this year).")
        parser.add_argument("--until", type=_day, help="Last day, YYYY-MM-DD (default: now).")
        parser.add_argument("--days", type=int, help="Only the last N days (for a daily cron job).")
        parser.add_argument(
            "--codes", nargs="+", default=sorted(history.PAYMENT_CODES), metavar="CODE",
            help="PayPal event codes counted as donations (default: %(default)s).",
        )
        parser.add_argument("--apply", action="store_true", help="Save the payments (default: only show them).")
        parser.add_argument("--list", action="store_true", help="List every payment found.")

    def handle(self, *args, **options):
        config = DonationSettings.objects.filter(pk=1).first()
        if config is None or not config.client_id or not config.encrypted_secret:
            raise CommandError("Enter the PayPal credentials in the donation settings first.")
        zone = timezone.get_current_timezone()
        now = timezone.now()
        if options["days"]:
            start = now - timedelta(days=options["days"])
        else:
            since = options["since"] or date(timezone.localdate().year, 1, 1)
            start = timezone.make_aware(datetime.combine(since, time.min), zone)
        end = now
        if options["until"]:
            end = min(now, timezone.make_aware(datetime.combine(options["until"] + timedelta(days=1), time.min), zone))
        if end <= start:
            raise CommandError("Nothing to read: the start is after the end.")
        if now - start > timedelta(days=3 * 365):
            raise CommandError("PayPal only keeps the last three years of transaction history.")

        self.stdout.write(f"PayPal {config.get_mode_display().lower()} account, {start:%Y-%m-%d} to {end:%Y-%m-%d %H:%M}")
        try:
            found = history.fetch(PayPal(config), start, end, set(options["codes"]), out=self.stdout.write)
        except PayPalError as exc:
            hint = ""
            if exc.log_reason == "paypal_http_403":
                hint = (" PayPal refused the request: tick \"Transaction search\" under the app's features in "
                        "PayPal's developer dashboard, then wait for it to take effect.")
            raise CommandError(f"{exc}{hint}") from exc

        by_year = defaultdict(lambda: {"count": 0, "subs": 0, "gross": 0, "fee": 0, "net": 0})
        by_code = defaultdict(lambda: [0, 0])
        for item in found.payments:
            by_code[item.code][0] += 1
            by_code[item.code][1] += item.gross_usd
            year = by_year[timezone.localtime(item.paid_at).year]
            year["count"] += 1
            year["subs"] += bool(item.subscription_id)
            year["gross"] += item.gross_usd
            year["fee"] += item.fee_usd
            year["net"] += item.net_usd
            if options["list"]:
                self.stdout.write(
                    f"  {timezone.localtime(item.paid_at):%Y-%m-%d} {item.paypal_id} {item.code} "
                    f"gross ${item.gross_usd} fee ${item.fee_usd} net ${item.net_usd}"
                    f"{' subscription' if item.subscription_id else ''}{' (' + item.note + ')' if item.note else ''}"
                )
        self.stdout.write("Donations found:")
        for year, totals in sorted(by_year.items()):
            self.stdout.write(
                f"  {year}: {totals['count']} payment(s), {totals['subs']} from subscriptions; "
                f"gross ${totals['gross']}, fees ${totals['fee']}, net ${totals['net']}"
            )
        if not by_year:
            self.stdout.write("  none")
        for code, (count, gross) in sorted(by_code.items()):
            self.stdout.write(f"  by type: {code} {history.PAYMENT_CODES.get(code, '')}: {count}, gross ${gross}")
        self.stdout.write(f"Refunds and reversals found: {len(found.adjustments)}")
        if found.skipped:
            self.stdout.write("Left out:")
            for reason, count in sorted(found.skipped.items()):
                self.stdout.write(f"  {count} x {reason}")

        if not options["apply"]:
            self.stdout.write("Nothing saved. Run again with --apply to save these.")
            return
        counts = history.apply(found, config.mode)
        self.stdout.write(
            f"Saved: {counts['added']} added, {counts['updated']} updated from PayPal's figures, "
            f"{counts['unchanged']} already recorded by the donations page; "
            f"{counts['adjustments']} refund(s)/reversal(s) added, "
            f"{counts['adjustments skipped']} for payments not in the ledger left out."
        )
