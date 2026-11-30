from .models import DonationSettings


def donations(request):
    config = DonationSettings.objects.filter(checkout_enabled=True).first()
    return {
        "donations_enabled": config is not None,
        "donations_sandbox": config is not None and config.mode == DonationSettings.SANDBOX,
    }
