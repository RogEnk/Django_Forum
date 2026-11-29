from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from apps.donations.money import gross_for_net


class FeeCoverageTests(SimpleTestCase):
    def test_rounds_up_the_gross_charge(self):
        self.assertEqual(
            gross_for_net(Decimal("5.00"), Decimal("0.029"), Decimal("0.30")),
            Decimal("5.46"),
        )

    def test_rejects_bad_inputs(self):
        for amount, rate, fixed in [
            (Decimal("0"), Decimal("0.029"), Decimal("0.30")),
            (Decimal("1.001"), Decimal("0.029"), Decimal("0.30")),
            (Decimal("1"), Decimal("1"), Decimal("0")),
            (Decimal("1"), Decimal("-0.01"), Decimal("0")),
            (Decimal("1"), Decimal("0"), Decimal("-0.01")),
            (Decimal("NaN"), Decimal("0"), Decimal("0")),
            (Decimal("1e100"), Decimal("0"), Decimal("0")),
        ]:
            with self.subTest(amount=amount, rate=rate, fixed=fixed):
                with self.assertRaises(ValidationError):
                    gross_for_net(amount, rate, fixed)
