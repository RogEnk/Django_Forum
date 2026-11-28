from django.db import migrations


def create(apps, schema_editor):
    Addon = apps.get_model("addons", "Addon")
    # Both start installed and imported, with files copied where earlier
    # imports put them.
    for key, folder in (("gallery", "ipb"), ("downloads", "ipb-downloads")):
        Addon.objects.get_or_create(key=key, defaults={"applied_folder": folder})
    # IPB's Pages add-on: only its import can be switched off.
    Addon.objects.get_or_create(key="pages")


class Migration(migrations.Migration):
    dependencies = [("addons", "0001_initial")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
