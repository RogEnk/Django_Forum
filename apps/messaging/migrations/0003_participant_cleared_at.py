from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0002_message_emails"),
    ]

    operations = [
        migrations.AddField(
            model_name="participant",
            name="cleared_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
