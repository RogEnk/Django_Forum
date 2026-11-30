# Live PayPal donations: orders remember their environment, imported
# payments remember where they came from.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("donations", "0008_webhookissue"),
    ]

    operations = [
        migrations.RenameField(
            model_name="donationsettings",
            old_name="sandbox_checkout_enabled",
            new_name="checkout_enabled",
        ),
        migrations.AlterField(
            model_name="donationsettings",
            name="checkout_enabled",
            field=models.BooleanField(
                default=False, verbose_name="Donations checkout enabled"
            ),
        ),
        migrations.AddField(
            model_name="donationorder",
            name="environment",
            field=models.CharField(
                choices=[("sandbox", "Sandbox"), ("live", "Live")],
                default="sandbox",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="payment",
            name="paypal_subscription_id",
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name="payment",
            name="source",
            field=models.CharField(
                choices=[
                    ("checkout", "Donations page"),
                    ("ipb", "Imported from IPB"),
                    ("paypal_history", "Imported from PayPal history"),
                ],
                default="checkout",
                max_length=20,
            ),
        ),
    ]
