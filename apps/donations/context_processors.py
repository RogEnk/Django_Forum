from .models import DonationSettings


def sandbox_donations(request):
    return {
        "sandbox_donations_enabled": DonationSettings.objects.filter(
            mode=DonationSettings.SANDBOX, sandbox_checkout_enabled=True,
        ).exists(),
    }
