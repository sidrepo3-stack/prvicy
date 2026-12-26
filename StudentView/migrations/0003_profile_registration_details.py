from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("StudentView", "0002_attendance_in_out"),
    ]

    operations = [
        migrations.AddField(
            model_name="deviceprofile",
            name="email",
            field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="deviceprofile",
            name="joining_date",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="deviceprofile",
            name="parent_phone",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="deviceprofile",
            name="student_phone",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
    ]
