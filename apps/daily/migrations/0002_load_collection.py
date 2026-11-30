from django.db import migrations


def load(apps, schema_editor):
    from apps.daily.services import load_bundled_into

    load_bundled_into(apps.get_model("daily", "DailyItem"))


class Migration(migrations.Migration):
    dependencies = [("daily", "0001_initial")]

    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
