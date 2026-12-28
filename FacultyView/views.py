from django.shortcuts import render, redirect
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.conf import settings
from django.utils.http import url_has_allowed_host_and_scheme
from functools import wraps
from urllib.parse import urlencode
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


def faculty_login_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.session.get("faculty_authenticated"):
            login_url = reverse("faculty_login")
            return redirect(f"{login_url}?{urlencode({'next': request.get_full_path()})}")
        return view_func(request, *args, **kwargs)

    return wrapped


def faculty_login(request):
    if request.session.get("faculty_authenticated"):
        next_url = request.GET.get("next") or "/"
        if not url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            next_url = "/"
        return redirect(next_url)

    error = None
    if request.method == "POST":
        username = request.POST.get("username", "")
        password = request.POST.get("password", "")
        if (
            username == settings.FACULTY_LOGIN_USERNAME
            and password == settings.FACULTY_LOGIN_PASSWORD
        ):
            request.session["faculty_authenticated"] = True
            request.session["faculty_username"] = username
            next_url = request.POST.get("next") or "/"
            if not url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                next_url = "/"
            return redirect(next_url)
        error = "Invalid username or password."

    return render(
        request,
        "FacultyView/Login.html",
        {"error": error, "next": request.GET.get("next") or request.POST.get("next", "")},
    )


def faculty_logout(request):
    request.session.pop("faculty_authenticated", None)
    request.session.pop("faculty_username", None)
    return redirect("faculty_login")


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


@faculty_login_required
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


@faculty_login_required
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


@faculty_login_required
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

    def format_time(value):
        if not value:
            return "-"
        if timezone.is_naive(value):
            value = timezone.make_aware(value)
        return timezone.localtime(value).strftime("%I:%M %p")

    workbook = Workbook()
    attendance_sheet = workbook.active
    attendance_sheet.title = "P and A"

    fixed_headers = ["Name", "Email", "Student Phone", "Parent Phone"]
    attendance_sheet.append(fixed_headers + [date(year, month, day).strftime("%d-%m-%Y") for day in range(1, days_in_month + 1)] + ["Present", "Absent"])

    month_end = date(year, month, days_in_month)
    profiles = DeviceProfile.objects.filter(joining_date__isnull=True) | DeviceProfile.objects.filter(joining_date__lte=month_end)
    profiles = profiles.distinct().order_by("name")

    attendance_records = Attendance.objects.filter(date__year=year, date__month=month).select_related("profile")
    attendance_by_profile = {}
    for attendance in attendance_records:
        attendance_by_profile.setdefault(attendance.profile_id, {})[attendance.date] = attendance

    for profile in profiles:
        joining_date = profile.joining_date
        if joining_date and joining_date > month_end:
            continue
        row = [profile.name, profile.email, profile.student_phone, profile.parent_phone]
        present_count = 0
        absent_count = 0
        for day in range(1, days_in_month + 1):
            attendance_date = date(year, month, day)
            attendance = attendance_by_profile.get(profile.id, {}).get(attendance_date)
            if joining_date and attendance_date < joining_date:
                value = ""
            elif attendance_date > today:
                value = ""
            elif attendance:
                value = "P"
                present_count += 1
            else:
                value = "A"
                absent_count += 1
            row.append(value)
        row.extend([present_count, absent_count])
        attendance_sheet.append(row)

    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    present_fill = PatternFill("solid", fgColor="C6EFCE")
    present_font = Font(color="006100", bold=True)
    absent_fill = PatternFill("solid", fgColor="FFC7CE")
    absent_font = Font(color="9C0006", bold=True)
    future_fill = PatternFill("solid", fgColor="E7E6E6")
    thin_gray = Side(style="thin", color="D9E2F3")

    for cell in attendance_sheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(bottom=thin_gray)
    attendance_sheet.row_dimensions[1].height = 24

    for row_number in range(2, attendance_sheet.max_row + 1):
        for column in range(5, 5 + days_in_month):
            cell = attendance_sheet.cell(row=row_number, column=column)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if cell.value == "P":
                cell.fill = present_fill
                cell.font = present_font
            elif cell.value == "A":
                cell.fill = absent_fill
                cell.font = absent_font
            else:
                cell.fill = future_fill
        present_column = 5 + days_in_month
        absent_column = present_column + 1
        attendance_sheet.cell(row=row_number, column=present_column).fill = present_fill
        attendance_sheet.cell(row=row_number, column=absent_column).fill = absent_fill
        for column in range(1, attendance_sheet.max_column + 1):
            attendance_sheet.cell(row=row_number, column=column).border = Border(bottom=thin_gray, right=thin_gray)

    attendance_sheet.freeze_panes = "E2"
    attendance_sheet.auto_filter.ref = f"A1:{get_column_letter(attendance_sheet.max_column)}{attendance_sheet.max_row}"
    attendance_sheet.column_dimensions["A"].width = 24
    attendance_sheet.column_dimensions["B"].width = 28
    attendance_sheet.column_dimensions["C"].width = 18
    attendance_sheet.column_dimensions["D"].width = 18
    for column in range(5, 5 + days_in_month):
        attendance_sheet.column_dimensions[get_column_letter(column)].width = 12
    attendance_sheet.column_dimensions[get_column_letter(5 + days_in_month)].width = 10
    attendance_sheet.column_dimensions[get_column_letter(6 + days_in_month)].width = 10
    attendance_sheet.sheet_view.showGridLines = False

    times_sheet = workbook.create_sheet("IN OUT Times")
    times_sheet.append(["Name", "Email", "Student Phone", "Parent Phone"])
    times_header_row = times_sheet.max_row
    for day in range(1, days_in_month + 1):
        times_sheet.cell(times_header_row, 5 + (day - 1) * 2, date(year, month, day).strftime("%d-%m-%Y"))
        times_sheet.merge_cells(start_row=times_header_row, start_column=5 + (day - 1) * 2, end_row=times_header_row, end_column=6 + (day - 1) * 2)
    times_sheet.append(["", "", "", ""] + [value for day in range(1, days_in_month + 1) for value in ("IN", "OUT")])

    for profile in profiles:
        joining_date = profile.joining_date
        if joining_date and joining_date > month_end:
            continue
        row = [profile.name, profile.email, profile.student_phone, profile.parent_phone]
        for day in range(1, days_in_month + 1):
            attendance_date = date(year, month, day)
            attendance = attendance_by_profile.get(profile.id, {}).get(attendance_date)
            if attendance:
                row.extend([format_time(attendance.check_in), format_time(attendance.check_out)])
            else:
                row.extend(["", ""])
        times_sheet.append(row)

    for row in (times_sheet[1], times_sheet[2]):
        for cell in row:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = Border(bottom=thin_gray)
    times_sheet.freeze_panes = "E3"
    times_sheet.column_dimensions["A"].width = 24
    times_sheet.column_dimensions["B"].width = 28
    times_sheet.column_dimensions["C"].width = 18
    times_sheet.column_dimensions["D"].width = 18
    for column in range(5, 5 + days_in_month * 2):
        times_sheet.column_dimensions[get_column_letter(column)].width = 11
    times_sheet.sheet_view.showGridLines = False

    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="attendance-{report_month.strftime("%Y-%m")}.xlsx"'
    workbook.save(response)
    return response

