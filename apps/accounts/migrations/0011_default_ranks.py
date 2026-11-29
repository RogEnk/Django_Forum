from django.db import migrations

# Suggested ranks: (title, posts needed, insignia). Admins can change them all.
RANKS = [
    ("Cadet", 0, "wings"),
    ("Airman", 10, "chevron-1"),
    ("Corporal", 25, "chevron-2"),
    ("Sergeant", 50, "chevron-3"),
    ("Staff Sergeant", 100, "chevron-3-rocker"),
    ("Second Lieutenant", 200, "bar-gold"),
    ("First Lieutenant", 350, "bar-silver"),
    ("Captain", 500, "bars-2"),
    ("Major", 750, "oak-gold"),
    ("Lieutenant Colonel", 1000, "oak-silver"),
    ("Colonel", 1500, "eagle"),
    ("Brigadier General", 2500, "star-1"),
    ("Major General", 4000, "star-2"),
    ("Lieutenant General", 6000, "star-3"),
    ("General", 10000, "star-4"),
]

# Reputation levels: net reputation (positive minus negative reactions).
LEVELS = [
    ("Nemesis", -300),
    ("Infamous", -150),
    ("Notorious", -75),
    ("Shady", -35),
    ("Disliked", -15),
    ("Questionable", -5),
    ("Noticed", 10),
    ("Liked", 50),
    ("Respected", 150),
    ("Highly Respected", 400),
    ("Legendary", 1000),
    ("Ace of Aces", 2500),
]


def add_defaults(apps, schema_editor):
    Rank = apps.get_model("accounts", "Rank")
    ReputationLevel = apps.get_model("accounts", "ReputationLevel")
    if not Rank.objects.exists():
        Rank.objects.bulk_create(Rank(title=t, posts=p, insignia=i) for t, p, i in RANKS)
    if not ReputationLevel.objects.exists():
        ReputationLevel.objects.bulk_create(ReputationLevel(name=n, points=p) for n, p in LEVELS)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0010_ranks_reputation")]
    operations = [migrations.RunPython(add_defaults, migrations.RunPython.noop)]
