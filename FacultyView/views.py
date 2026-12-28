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
from datetime import datetime, date
from django.db import transaction
from calendar import monthrange
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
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
                "current_month": timezone.localdate().strftime("%Y-%m"),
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
    month_value = request.GET.get("month", "").strip()
    try:
        report_month = datetime.strptime(month_value, "%Y-%m").date().replace(day=1) if month_value else timezone.localdate().replace(day=1)
    except ValueError:
        report_month = timezone.localdate().replace(day=1)

    year = report_month.year
    month = report_month.month
    days_in_month = monthrange(year, month)[1]
    today = timezone.localdate()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = f"Attendance {report_month.strftime('%B %Y')}"[:31]

    fixed_headers = ["Name", "Email", "Student Phone", "Parent Phone"]
    date_headers = [str(day) for day in range(1, days_in_month + 1)]
    sheet.append(fixed_headers + date_headers + ["Present", "Absent"])

    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    thin_gray = Side(style="thin", color="D9E2F3")
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(bottom=thin_gray)
    sheet.row_dimensions[1].height = 24

    month_end = date(year, month, days_in_month)
    profiles = DeviceProfile.objects.filter(
        joining_date__isnull=True
    ) | DeviceProfile.objects.filter(joining_date__lte=month_end)
    profiles = profiles.distinct().order_by("name")

    attendance_dates = Attendance.objects.filter(
        date__year=year,
        date__month=month,
    ).values_list("profile_id", "date")
    present_by_profile = {}
    for profile_id, attendance_date in attendance_dates:
        present_by_profile.setdefault(profile_id, set()).add(attendance_date)

    present_fill = PatternFill("solid", fgColor="C6EFCE")
    present_font = Font(color="006100", bold=True)
    absent_fill = PatternFill("solid", fgColor="FFC7CE")
    absent_font = Font(color="9C0006", bold=True)
    future_fill = PatternFill("solid", fgColor="E7E6E6")

    for profile in profiles:
        joining_date = profile.joining_date
        if joining_date and joining_date > month_end:
            continue

        row = [profile.name, profile.email, profile.student_phone, profile.parent_phone]
        present_count = 0
        absent_count = 0
        for day in range(1, days_in_month + 1):
            attendance_date = date(year, month, day)
            if joining_date and attendance_date < joining_date:
                value = ""
            elif attendance_date > today:
                value = ""
            elif attendance_date in present_by_profile.get(profile.id, set()):
                value = "P"
                present_count += 1
            else:
                value = "A"
                absent_count += 1
            row.append(value)
        row.extend([present_count, absent_count])
        sheet.append(row)

    for row_number in range(2, sheet.max_row + 1):
        sheet.cell(row=row_number, column=1).alignment = Alignment(vertical="center")
        for column in range(5, 5 + days_in_month):
            cell = sheet.cell(row=row_number, column=column)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if cell.value == "P":
                cell.fill = present_fill
                cell.font = present_font
            elif cell.value == "A":
                cell.fill = absent_fill
                cell.font = absent_font
            else:
                cell.fill = future_fill
        sheet.cell(row=row_number, column=5 + days_in_month).fill = present_fill
        sheet.cell(row=row_number, column=6 + days_in_month).fill = absent_fill
        for column in range(1, sheet.max_column + 1):
            sheet.cell(row=row_number, column=column).border = Border(bottom=thin_gray, right=thin_gray)

    sheet.freeze_panes = "E2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(sheet.max_column)}{sheet.max_row}"
    sheet.column_dimensions["A"].width = 24
    sheet.column_dimensions["B"].width = 28
    sheet.column_dimensions["C"].width = 18
    sheet.column_dimensions["D"].width = 18
    for column in range(5, 5 + days_in_month):
        sheet.column_dimensions[get_column_letter(column)].width = 4
    sheet.column_dimensions[get_column_letter(5 + days_in_month)].width = 10
    sheet.column_dimensions[get_column_letter(6 + days_in_month)].width = 10
    sheet.sheet_view.showGridLines = False

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="attendance-{report_month.strftime("%Y-%m")}.xlsx"'
    workbook.save(response)
    return response
