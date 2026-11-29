from django.db import migrations


def set_values(apps, schema_editor):
    """Confused and Sad don't change reputation, as in IPB; add a Dislike that takes one away."""
    Reaction = apps.get_model("forums", "Reaction")
    for reaction in Reaction.objects.all():
        if reaction.name.lower() in ("confused", "sad"):
            reaction.value = 0
            reaction.save(update_fields=["value"])
    if not Reaction.objects.filter(value__lt=0).exists() and not Reaction.objects.filter(name__iexact="dislike").exists():
        last = Reaction.objects.order_by("-position").first()
        Reaction.objects.create(
            name="Dislike", emoji="1f44e", value=-1, position=(last.position + 1) if last else 1,
        )


class Migration(migrations.Migration):
    dependencies = [("forums", "0010_reaction_value")]
    operations = [migrations.RunPython(set_values, migrations.RunPython.noop)]
