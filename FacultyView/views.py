from django.shortcuts import render
from django.http import HttpResponseRedirect
from django.urls import reverse
from .models import Student
import qrcode
import os
from StudentView.views import present
from StudentView.models import Attendance
from django.utils import timezone
from django.http import HttpResponse
from openpyxl import Workbook


def qrgenerator(request):
    link = os.getenv("PUBLIC_APP_URL", request.build_absolute_uri("/qr_attendance"))
    if not link.endswith("/qr_attendance"):
        link = link.rstrip("/") + "/qr_attendance"

    # Function to generate and display a QR code
    def generate_qr_code(link):
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )
        qr.add_data(link)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        img.save("FacultyView/static/FacultyView/qrcode.png")

    generate_qr_code(link)


def faculty_view(request):
    if request.method == "POST":
        student_roll = request.POST["student_id"]
        student = Student.objects.get(s_roll=student_roll)
        if student in present:
            present.remove(student)
        return HttpResponseRedirect("/")

    else:
        qrgenerator(request)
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
    return render(
        request,
        "StudentView/StudentViewIndex.html",
        {
            "students": students,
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
