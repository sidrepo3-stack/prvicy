from django.db import models
from django.utils import timezone
import uuid


class DeviceProfile(models.Model):
    COURSE_CHOICES = (
        ("MS Office", "MS Office"),
        ("Adv Excel", "Adv Excel"),
        ("GST Tally", "GST Tally"),
        ("Adv. Tally Prime", "Adv. Tally Prime"),
        ("ICOP Specialist", "ICOP Specialist"),
        ("V Model", "V Model"),
        ("Custom", "Custom"),
    )

    name = models.CharField(max_length=100)
    batch_time = models.CharField(max_length=5)
    batch_end = models.CharField(max_length=5, default="17:00")
    email = models.EmailField(max_length=254, blank=True, default="")
    student_phone = models.CharField(max_length=20, blank=True, default="")
    parent_phone = models.CharField(max_length=20, blank=True, default="")
    joining_date = models.DateField(null=True, blank=True)
    course_name = models.CharField(max_length=100, blank=True, default="")
    course_custom = models.CharField(max_length=100, blank=True, default="")
    current_course = models.CharField(max_length=100, blank=True, default="")
    current_course_custom = models.CharField(max_length=100, blank=True, default="")
    device_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    def __str__(self):
        return f"{self.name} ({self.batch_time})"


class Attendance(models.Model):
    profile = models.ForeignKey(DeviceProfile, on_delete=models.CASCADE)
    date = models.DateField()
    marked_at = models.DateTimeField(auto_now_add=True)
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20)

    class Meta:
        unique_together = ("profile", "date")

    @property
    def total_minutes(self):
        if not self.check_in:
            return None
        end = self.check_out or timezone.now()
        if timezone.is_aware(self.check_in) and timezone.is_aware(end):
            return int((end - self.check_in).total_seconds() // 60)
        return int((timezone.make_aware(end) - timezone.make_aware(self.check_in)).total_seconds() // 60)

    @property
    def total_time(self):
        minutes = self.total_minutes
        if minutes is None:
            return "-"
        hours, remaining_minutes = divmod(minutes, 60)
        return f"{hours}h {remaining_minutes}m"

    def __str__(self):
        return f"{self.profile.name} - {self.date} - {self.status}"
