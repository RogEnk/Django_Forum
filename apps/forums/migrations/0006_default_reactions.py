from django.db import migrations

DEFAULTS = [
    ("Like", "1f44d", False),
    ("Haha", "1f602", True),
    ("Thanks", "1f64f", False),
    ("Confused", "1f615", False),
    ("Sad", "1f622", False),
]


def add_defaults(apps, schema_editor):
    Reaction = apps.get_model("forums", "Reaction")
    for position, (name, emoji, laugh) in enumerate(DEFAULTS, 1):
        Reaction.objects.get_or_create(name=name, defaults={"emoji": emoji, "position": position, "is_laugh": laugh})


class Migration(migrations.Migration):
    dependencies = [("forums", "0005_reactions")]
    operations = [migrations.RunPython(add_defaults, migrations.RunPython.noop)]
