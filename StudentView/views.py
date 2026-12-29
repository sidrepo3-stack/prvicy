from datetime import datetime
import math
import uuid
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from django.conf import settings
from django.shortcuts import redirect, render
from django.utils import timezone
from FacultyView.models import Student
from django.http import HttpResponseRedirect
from .models import Attendance, DeviceProfile

present = set()


def _distance_meters(latitude, longitude):
    venue_latitude = math.radians(settings.QR_ATTENDANCE_LATITUDE)
    venue_longitude = math.radians(settings.QR_ATTENDANCE_LONGITUDE)
    latitude = math.radians(latitude)
    longitude = math.radians(longitude)
    latitude_delta = latitude - venue_latitude
    longitude_delta = longitude - venue_longitude
    haversine = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(venue_latitude)
        * math.cos(latitude)
        * math.sin(longitude_delta / 2) ** 2
    )
    return 6371000 * 2 * math.atan2(math.sqrt(haversine), math.sqrt(1 - haversine))


def _attendance_status(batch_time):
    try:
        scheduled = datetime.strptime(batch_time, "%H:%M").time()
        now = timezone.localtime().time().replace(tzinfo=None)
        scheduled_minutes = scheduled.hour * 60 + scheduled.minute
        now_minutes = now.hour * 60 + now.minute
        return "On time" if now_minutes <= scheduled_minutes + 15 else "Late"
    except (TypeError, ValueError):
        return "On time"


def qr_attendance(request):
    token_value = request.COOKIES.get("qr_device_token")
    profile = None
    if token_value:
        profile = DeviceProfile.objects.filter(device_token=token_value).first()

    if request.method == "POST":
        try:
            latitude = float(request.POST.get("latitude"))
            longitude = float(request.POST.get("longitude"))
        except (TypeError, ValueError):
            return render(
                request,
                "StudentView/QRAttendance.html",
                {"recognized": profile is not None, "profile": profile, "location_error": "Location is required. Please allow location access and try again."},
            )

        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            return render(
                request,
                "StudentView/QRAttendance.html",
                {"recognized": profile is not None, "profile": profile, "location_error": "Invalid location received."},
            )

        distance = _distance_meters(latitude, longitude)
        if distance > settings.QR_ATTENDANCE_RADIUS_METERS:
            return render(
                request,
                "StudentView/QRAttendance.html",
                {
                    "recognized": profile is not None,
                    "profile": profile,
                    "location_error": f"You are outside the allowed attendance area ({distance:.1f}m away, allowed {settings.QR_ATTENDANCE_RADIUS_METERS:.0f}m).",
                },
            )

        if profile is None:
            name = request.POST.get("name", "").strip()
            batch_time = request.POST.get("batch_time", "").strip()
            batch_end = request.POST.get("batch_end", "").strip()
            email = request.POST.get("email", "").strip()
            student_phone = request.POST.get("student_phone", "").strip()
            parent_phone = request.POST.get("parent_phone", "").strip()
            joining_date_value = request.POST.get("joining_date", "").strip()
            current_course_value = request.POST.get("current_course", "").strip()
            current_course_custom_value = request.POST.get("current_course_custom", "").strip()
            if not all([name, batch_time, batch_end, email, student_phone, parent_phone, joining_date_value]):
                return render(
                    request,
                    "StudentView/QRAttendance.html",
                    {"recognized": False, "registration_error": "Name, email, student phone, parent phone, joining date, batch start time, and batch end time are required."},
                )
            try:
                start = datetime.strptime(batch_time, "%H:%M")
                end = datetime.strptime(batch_end, "%H:%M")
                joining_date = datetime.strptime(joining_date_value, "%Y-%m-%d").date()
            except ValueError:
                return render(
                    request,
                    "StudentView/QRAttendance.html",
                    {"recognized": False, "registration_error": "Enter valid batch times and joining date."},
                )
            if end <= start:
                return render(
                    request,
                    "StudentView/QRAttendance.html",
                    {"recognized": False, "registration_error": "Batch end time must be after start time."},
                )
            try:
                validate_email(email)
            except ValidationError:
                return render(
                    request,
                    "StudentView/QRAttendance.html",
                    {"recognized": False, "registration_error": "Enter a valid email address."},
                )
            phone_digits = "".join(character for character in student_phone + parent_phone if character.isdigit())
            if len(phone_digits) < 14 or any(not (character.isdigit() or character in "+- ()") for character in student_phone + parent_phone):
                return render(
                    request,
                    "StudentView/QRAttendance.html",
                    {"recognized": False, "registration_error": "Enter valid student and parent phone numbers."},
                )
            profile = DeviceProfile.objects.create(
                name=name,
                batch_time=batch_time,
                batch_end=batch_end,
                email=email,
                student_phone=student_phone,
                parent_phone=parent_phone,
                joining_date=joining_date,
                current_course=current_course_value,
                current_course_custom=current_course_custom_value,
                device_token=uuid.uuid4(),
            )
        else:
            current_course_value = request.POST.get("current_course", "").strip()
            current_course_custom_value = request.POST.get("current_course_custom", "").strip()
            if current_course_value:
                profile.current_course = current_course_value
            if current_course_custom_value:
                profile.current_course_custom = current_course_custom_value
            profile.save(update_fields=["current_course", "current_course_custom"])

        today = timezone.localdate()
        now = timezone.now()
        attendance, created = Attendance.objects.get_or_create(
            profile=profile,
            date=today,
            defaults={"status": _attendance_status(profile.batch_time)},
        )
        if attendance.check_out:
            response = redirect(f"/submitted?action=completed&attendance_status={attendance.status}&date={today}")
        elif attendance.check_in:
            attendance.check_out = now
            attendance.save(update_fields=["check_out"])
            response = redirect(f"/submitted?action=OUT&attendance_status={attendance.status}&date={today}")
        else:
            attendance.check_in = now
            attendance.save(update_fields=["check_in"])
            response = redirect(f"/submitted?action=IN&attendance_status={attendance.status}&date={today}")
        response.set_cookie("qr_device_token", str(profile.device_token), max_age=365 * 24 * 60 * 60, samesite="Lax")
        return response

    return render(
        request,
        "StudentView/QRAttendance.html",
        {"recognized": profile is not None, "profile": profile},
    )


def add_manually_post(request):
    student_roll = request.POST["student-name"]
    student = Student.objects.get(s_roll=student_roll)
    present.add(student)
    return HttpResponseRedirect("/submitted")


def submitted(request):
    token_value = request.COOKIES.get("qr_device_token")
    profile = None
    if token_value:
        profile = DeviceProfile.objects.filter(device_token=token_value).first()
    action = request.GET.get("action", "")
    date = request.GET.get("date", "")
    attendance_status = request.GET.get("attendance_status", "")
    attendance = None
    if profile:
        from datetime import date as date_type
        try:
            attendance = Attendance.objects.filter(profile=profile, date=date_type.fromisoformat(date)).first()
        except (TypeError, ValueError):
            attendance = Attendance.objects.filter(profile=profile).order_by("-date").first()
    return render(
        request,
        "StudentView/Submitted.html",
        {
            "profile": profile,
            "action": action,
            "attendance_status": attendance_status,
            "attendance": attendance,
        },
    )
