# Generated for QR attendance device profiles.
from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="DeviceProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=100)),
                ("batch_time", models.CharField(max_length=5)),
                ("device_token", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
            ],
        ),
        migrations.CreateModel(
            name="Attendance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("date", models.DateField()),
                ("marked_at", models.DateTimeField(auto_now_add=True)),
                ("status", models.CharField(max_length=20)),
                ("profile", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="StudentView.deviceprofile")),
            ],
            options={"unique_together": (("profile", "date"),)},
        ),
    ]
