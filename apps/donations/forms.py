from decimal import Decimal
from datetime import date
import re

from django import forms

from .models import Campaign, DonationOrder, DonationSettings
from .paypal import IDENTIFIER


class CampaignForm(forms.ModelForm):
    year = forms.IntegerField(min_value=1, max_value=9999)

    class Meta:
        model = Campaign
        fields = ("year", "target_usd")
        labels = {"target_usd": "Annual target (USD)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["year"].disabled = True


class DonationSettingsForm(forms.ModelForm):
    client_secret = forms.CharField(
        required=False, max_length=512, widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to keep the current secret. It cannot be displayed after saving.",
    )

    class Meta:
        model = DonationSettings
        fields = ("mode", "client_id", "client_secret", "webhook_id", "checkout_enabled",
                  "monthly_plan_id", "monthly_presets",
                  "fee_coverage_enabled", "fee_rate", "fee_fixed_usd")
        help_texts = {
            "fee_rate": "Estimated percentage as a decimal, for example 0.029 for 2.9%.",
        }

    def clean(self):
        data = super().clean()
        if data.get("fee_coverage_enabled"):
            rate, fixed = data.get("fee_rate"), data.get("fee_fixed_usd")
            if rate is None or fixed is None or rate < 0 or rate >= 1 or fixed < 0:
                raise forms.ValidationError("Provide a valid fee rate and nonnegative fixed fee before enabling fee coverage.")
        mode = data.get("mode")
        changing_mode = bool(self.instance.pk) and mode != self.instance.mode
        if changing_mode:
            if not data.get("client_secret"):
                raise forms.ValidationError("Enter the corresponding PayPal secret when changing environments.")
            if mode == DonationSettings.SANDBOX and DonationOrder.objects.filter(
                environment=DonationSettings.LIVE,
            ).exists():
                raise forms.ValidationError("Live donations have been made, so the sandbox can no longer be used.")
            if data.get("client_id") == self.instance.client_id:
                raise forms.ValidationError("Enter the client ID of the PayPal app for the new environment.")
            if data.get("webhook_id") and data.get("webhook_id") == self.instance.webhook_id:
                raise forms.ValidationError("Enter the webhook ID registered in the new environment.")
            if data.get("monthly_plan_id") and data.get("monthly_plan_id") == self.instance.monthly_plan_id:
                raise forms.ValidationError("Sandbox and live plans differ: enter the new environment's plan ID, or leave it blank.")
            if data.get("checkout_enabled"):
                raise forms.ValidationError(
                    "Save the new environment with checkout off first, test the connection, then turn checkout on."
                )
        elif data.get("client_id") != self.instance.client_id and DonationOrder.objects.filter(
            environment=self.instance.mode,
        ).exists():
            raise forms.ValidationError("The PayPal account cannot be changed while donation history exists.")
        if data.get("checkout_enabled"):
            if not data.get("client_id") or not data.get("webhook_id") or (
                not data.get("client_secret") and not self.instance.encrypted_secret
            ):
                raise forms.ValidationError("Configure PayPal credentials and a webhook ID before enabling checkout.")
        return data

    def clean_monthly_presets(self):
        value = self.cleaned_data["monthly_presets"]
        if not value:
            return ""
        try:
            parts = [Decimal(part.strip()) for part in value.split(",")]
            if not parts or len(parts) > 10 or any(
                not item.is_finite() or item <= 0 or item >= Decimal("10000000000")
                or item.as_tuple().exponent < -2 for item in parts
            ):
                raise ValueError
        except (ValueError, ArithmeticError):
            raise forms.ValidationError("Enter up to 10 positive USD amounts, separated by commas.")
        return ", ".join(format(item, ".2f") for item in parts)

    def clean_monthly_plan_id(self):
        value = self.cleaned_data["monthly_plan_id"]
        if value and not IDENTIFIER.fullmatch(value):
            raise forms.ValidationError("Enter only the PayPal plan ID, without a label or extra characters.")
        return value

    def clean_webhook_id(self):
        value = self.cleaned_data["webhook_id"]
        if value and not re.fullmatch(r"[A-Za-z0-9]{1,50}", value):
            raise forms.ValidationError("Enter the webhook registration ID, not an event ID or label.")
        return value


class DonationForm(forms.Form):
    amount_usd = forms.DecimalField(
        label="Donation amount (USD)", min_value=Decimal("0.01"), max_digits=12, decimal_places=2,
    )
    anonymous = forms.BooleanField(required=False, label="Donate anonymously")
    cover_fees = forms.BooleanField(required=False, label="Cover estimated PayPal fees")
    monthly = forms.BooleanField(required=False, label="Donate monthly")

    def __init__(self, *args, allow_fee_coverage=False, authenticated=False, allow_monthly=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not allow_fee_coverage:
            del self.fields["cover_fees"]
        if not authenticated:
            del self.fields["anonymous"]
        if not allow_monthly:
            del self.fields["monthly"]
        else:
            self.fields["amount_usd"].widget.attrs["list"] = "monthly-presets"


class SubscriptionHistoryForm(forms.Form):
    start = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))

    def clean_end(self):
        value = self.cleaned_data["end"]
        if value == date.max:
            raise forms.ValidationError("Choose an earlier end date.")
        return value
