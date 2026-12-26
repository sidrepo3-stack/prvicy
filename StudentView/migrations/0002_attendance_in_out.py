from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("StudentView", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="deviceprofile",
            name="batch_end",
            field=models.CharField(default="17:00", max_length=5),
        ),
        migrations.AddField(
            model_name="attendance",
            name="check_in",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="attendance",
            name="check_out",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
