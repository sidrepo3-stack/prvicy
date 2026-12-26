from django.shortcuts import render
from django.http import HttpResponseRedirect
from django.urls import reverse
from .models import Student
import qrcode
import os
from io import BytesIO
from StudentView.views import present
from StudentView.models import Attendance
from django.utils import timezone
from django.http import HttpResponse
from django.contrib import messages
from datetime import datetime
from django.db import transaction
from openpyxl import Workbook
from StudentView.models import DeviceProfile


def qrgenerator(request):
    link = request.build_absolute_uri("/qr_attendance")

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(link)
    qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white"), link


def attendance_qr(request):
    image, _ = qrgenerator(request)
    output = BytesIO()
    image.save(output, "PNG")
    return HttpResponse(output.getvalue(), content_type="image/png")


def faculty_view(request):
    if request.method == "POST":
        if "attendance_id" in request.POST:
            Attendance.objects.filter(id=request.POST["attendance_id"]).delete()
            return HttpResponseRedirect("/")
        student_roll = request.POST["student_id"]
        student = Student.objects.get(s_roll=student_roll)
        if student in present:
            present.remove(student)
        return HttpResponseRedirect("/")

    else:
        qr_attendance = Attendance.objects.filter(date=timezone.localdate()).select_related("profile").order_by("marked_at")
        return render(
            request,
            "FacultyView/FacultyViewIndex.html",
            {
                "students": present,
                "qr_attendance": qr_attendance,
            },
        )


def add_manually(request):
    students = Student.objects.all().order_by("s_roll")
    if request.method == "POST" and "remove_student" in request.POST:
        Student.objects.filter(s_roll=request.POST["remove_student"]).delete()
        messages.success(request, "Student removed.")
        return HttpResponseRedirect("/add_manually")

    if request.method == "POST" and "remove_attendance" in request.POST:
        Attendance.objects.filter(id=request.POST["remove_attendance"]).delete()
        messages.success(request, "Attendance record removed.")
        return HttpResponseRedirect("/add_manually")

    if request.method == "POST" and "manual-entry" in request.POST:
        name = request.POST.get("manual_name", "").strip()
        date_value = request.POST.get("manual_date", "").strip()
        in_value = request.POST.get("manual_in", "").strip()
        out_value = request.POST.get("manual_out", "").strip()
        try:
            attendance_date = datetime.strptime(date_value, "%Y-%m-%d").date()
            in_time = datetime.strptime(in_value, "%H:%M").time()
            check_in = timezone.make_aware(datetime.combine(attendance_date, in_time))
            check_out = None
            if out_value:
                out_time = datetime.strptime(out_value, "%H:%M").time()
                check_out = timezone.make_aware(datetime.combine(attendance_date, out_time))
                if check_out < check_in:
                    raise ValueError("OUT time cannot be earlier than IN time.")
        except (TypeError, ValueError):
            messages.error(request, "Please enter a valid name, date, IN time and OUT time.")
            return render(
                request,
                "StudentView/StudentViewIndex.html",
                {"students": students, "manual_error": "Please enter valid attendance details."},
            )

        if not name:
            messages.error(request, "Name is required.")
            return render(
                request,
                "StudentView/StudentViewIndex.html",
                {"students": students, "manual_error": "Name is required."},
            )

        batch_time = in_value
        batch_end = out_value or "23:59"
        with transaction.atomic():
            profile = DeviceProfile.objects.filter(name=name).first()
            if profile is None:
                profile = DeviceProfile.objects.create(
                    name=name,
                    batch_time=batch_time,
                    batch_end=batch_end,
                )
            attendance, _ = Attendance.objects.update_or_create(
                profile=profile,
                date=attendance_date,
                defaults={
                    "check_in": check_in,
                    "check_out": check_out,
                    "status": "On time",
                },
            )
        messages.success(request, f"Manual attendance saved for {name}.")
        return HttpResponseRedirect("/add_manually")

    return render(
        request,
        "StudentView/StudentViewIndex.html",
        {
            "students": students,
            "attendance_records": Attendance.objects.select_related("profile").order_by("-date", "-marked_at"),
        },
    )


def export_attendance_excel(request):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Attendance"
    sheet.append([
        "Name",
        "Batch Start",
        "Batch End",
        "Date",
        "IN Time",
        "OUT Time",
        "Total Time",
        "Status",
    ])

    records = Attendance.objects.select_related("profile").order_by("date", "profile__name")
    for attendance in records:
        sheet.append([
            attendance.profile.name,
            attendance.profile.batch_time,
            attendance.profile.batch_end,
            attendance.date.isoformat(),
            timezone.localtime(attendance.check_in).strftime("%Y-%m-%d %I:%M %p") if attendance.check_in else "",
            timezone.localtime(attendance.check_out).strftime("%Y-%m-%d %I:%M %p") if attendance.check_out else "",
            attendance.total_time,
            attendance.status,
        ])

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="qr-attendance.xlsx"'
    workbook.save(response)
    return response
