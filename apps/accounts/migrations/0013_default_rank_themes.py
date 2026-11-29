from django.db import migrations

# Rank themes besides Military: {name: [(title, posts needed, Noto Emoji code point)]}.
THEMES = {
    "Peasant to King": [
        ("Peasant", 0, "1f9d1-200d-1f33e"),
        ("Villager", 10, "1f3e1"),
        ("Squire", 25, "1f6e1-fe0f"),
        ("Man-at-Arms", 50, "1f5e1-fe0f"),
        ("Knight", 100, "2694-fe0f"),
        ("Baron", 250, "1f3f0"),
        ("Viscount", 500, "1f40e"),
        ("Earl", 1000, "1f4dc"),
        ("Duke", 2000, "1f981"),
        ("Prince", 4000, "1f934"),
        ("King", 10000, "1f451"),
    ],
    "Aviation Career": [
        ("Passenger", 0, "1f3ab"),
        ("Ground Crew", 10, "1f9ba"),
        ("Student Pilot", 25, "1f4d6"),
        ("Private Pilot", 50, "1f6e9-fe0f"),
        ("Instrument Rated", 100, "1f9ed"),
        ("Commercial Pilot", 250, "2708-fe0f"),
        ("Flight Instructor", 500, "1f9d1-200d-2708-fe0f"),
        ("Airline Captain", 1000, "1f6eb"),
        ("Chief Pilot", 2000, "1f3c5"),
        ("Test Pilot", 4000, "26a1"),
        ("Astronaut", 10000, "1f680"),
    ],
    "Ages of Life": [
        ("Newborn", 0, "1f476"),
        ("Toddler", 10, "1f37c"),
        ("Kid", 25, "1f9d2"),
        ("Teenager", 50, "1f6f9"),
        ("Young Adult", 100, "1f9d1"),
        ("Grown-up", 250, "1f4bc"),
        ("Middle-aged", 500, "1f9d4"),
        ("Silver Fox", 1000, "1f98a"),
        ("Old Timer", 2000, "1f9d3"),
        ("Elder", 4000, "1f474"),
        ("Ancient", 7000, "1f9d9"),
        ("Fossil", 10000, "1f996"),
    ],
    "Corporate Ladder": [
        ("Intern", 0, "2615"),
        ("Trainee", 10, "1f4ce"),
        ("Junior", 25, "1f5c2-fe0f"),
        ("Associate", 50, "1f58a-fe0f"),
        ("Senior", 100, "1f4c8"),
        ("Team Lead", 250, "1f4cb"),
        ("Manager", 500, "1f454"),
        ("Director", 1000, "1f3e2"),
        ("Vice President", 2000, "1f4b0"),
        ("CEO", 4000, "1f3a9"),
        ("Chairman of the Board", 10000, "1f3c6"),
    ],
    "Gamer": [
        ("Noob", 0, "1f423"),
        ("Rookie", 10, "1f3ae"),
        ("Player", 25, "1f579-fe0f"),
        ("Regular", 50, "1f3af"),
        ("Veteran", 100, "1f396-fe0f"),
        ("Pro", 250, "2b50"),
        ("Elite", 500, "1f48e"),
        ("Master", 1000, "1f525"),
        ("Grandmaster", 2000, "1f31f"),
        ("Legend", 4000, "1f409"),
        ("Godlike", 10000, "1f30c"),
    ],
}


def add_themes(apps, schema_editor):
    RankSet = apps.get_model("accounts", "RankSet")
    Rank = apps.get_model("accounts", "Rank")
    military, _ = RankSet.objects.get_or_create(name="Military", defaults={"position": 1})
    if not RankSet.objects.filter(is_active=True).exists():
        military.is_active = True
        military.save(update_fields=["is_active"])
    Rank.objects.filter(rank_set__isnull=True).update(rank_set=military)
    for position, (name, ranks) in enumerate(THEMES.items(), 2):
        theme, created = RankSet.objects.get_or_create(name=name, defaults={"position": position})
        if created:
            Rank.objects.bulk_create(Rank(rank_set=theme, title=t, posts=p, emoji=e) for t, p, e in ranks)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0012_rank_themes")]
    operations = [migrations.RunPython(add_themes, migrations.RunPython.noop)]
