from django.db import migrations

# {theme: {current title: (gender-neutral title, female title, male title, icon or None)}}.
# Only default ranks still carrying their original title are changed.
TITLES = {
    "Peasant to King": {
        "Man-at-Arms": ("Guard", "Shieldmaiden", "Man-at-Arms", None),
        "Knight": ("Knight", "Dame", "Knight", None),
        "Baron": ("Noble", "Baroness", "Baron", None),
        "Viscount": ("Peer of the Realm", "Viscountess", "Viscount", None),
        "Earl": ("Magnate", "Countess", "Earl", None),
        "Duke": ("Grand Noble", "Duchess", "Duke", None),
        "Prince": ("Heir to the Throne", "Princess", "Prince", "1fac5"),
        "King": ("Monarch", "Queen", "King", None),
    },
    "Ages of Life": {
        "Kid": ("Kid", "Girl", "Boy", None),
        "Young Adult": ("Young Adult", "Young Woman", "Young Man", None),
        "Middle-aged": ("Middle-aged", "", "", "1f453"),
        "Elder": ("Elder", "", "", "1f989"),
    },
    "Corporate Ladder": {
        "Chairman of the Board": ("Chair of the Board", "Chairwoman of the Board", "Chairman of the Board", None),
    },
}


def set_titles(apps, schema_editor):
    RankSet = apps.get_model("accounts", "RankSet")
    Rank = apps.get_model("accounts", "Rank")
    for theme_name, titles in TITLES.items():
        theme = RankSet.objects.filter(name=theme_name).first()
        if theme is None:
            continue
        if theme_name == "Peasant to King":
            theme.name = "Peasant to Monarch"
            if not RankSet.objects.filter(name=theme.name).exists():
                theme.save(update_fields=["name"])
        for old, (neutral, female, male, icon) in titles.items():
            for rank in Rank.objects.filter(rank_set=theme, title=old):
                rank.title, rank.title_female, rank.title_male = neutral, female, male
                if icon:
                    rank.emoji = icon
                rank.save()


class Migration(migrations.Migration):
    dependencies = [("accounts", "0014_gender_rank_titles")]
    operations = [migrations.RunPython(set_titles, migrations.RunPython.noop)]
