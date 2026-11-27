"""Site themes members can choose. The look lives in static/css/themes.css."""

THEMES = {
    "": {"name": "Classic", "fonts": ""},
    "warbird": {
        "name": "Warbird",
        "fonts": "family=Black+Ops+One&family=Roboto+Condensed:wght@400;600;700",
    },
    "barnstormer": {
        "name": "Barnstormer",
        "fonts": "family=Abril+Fatface&family=Lora:ital,wght@0,400;0,600;1,400",
    },
    "coldwar": {
        "name": "Cold War",
        "fonts": "family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;600",
    },
    "flightops": {
        "name": "Flight Ops",
        "fonts": "family=Rajdhani:wght@500;600;700&family=Barlow:wght@400;500;600&family=JetBrains+Mono:wght@500",
    },
}
CHOICES = [(key, theme["name"]) for key, theme in THEMES.items()]
COOKIE = "theme"


def current_theme(request):
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        key = user.theme
    else:
        key = request.COOKIES.get(COOKIE, "")
    return key if key in THEMES else ""
