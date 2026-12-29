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

    def course_display(profile):
        name = (profile.course_name or "").strip()
        if name == "Custom":
            return (profile.course_custom or "").strip() or "Custom"
        return name or ""

    def current_course_display(profile):
        name = (profile.current_course or "").strip()
        if name == "Custom":
            return (profile.current_course_custom or "").strip() or "Custom"
        return name or ""

    workbook = Workbook()
    ws = workbook.active
    ws.title = "DAILY ATTENDENCE"

    fixed_headers = [
        "SR.NO",
        "BATCH TIME",
        "STUDENTS NAME",
        "SELF NUMBER",
        "PARENTS NUMBER",
        "EMAIL ID",
        "DOB",
        "COURSES",
        "RUNNING COURSE",
        "JOINING DATE",
        "END DATE",
    ]
    spacer_cols = 2  # L, M empty like sample
    fixed_count = len(fixed_headers)

    title = f"STUDENTS ATTENDENCE REPORT {report_month.strftime('%B %Y').upper()}"
    total_cols = fixed_count + spacer_cols + days_in_month
    ws.append([title] + [""] * (total_cols - 1))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=fixed_count)
    title_cell = ws.cell(row=1, column=1)
    title_cell.font = Font(name="Algerian", size=28, bold=True)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 45

    header_row = fixed_headers + [""] * spacer_cols + [date(year, month, day) for day in range(1, days_in_month + 1)]
    ws.append(header_row)

    ws.append([""] * total_cols)  # spacer row (row 3) like sample

    month_end = date(year, month, days_in_month)
    profiles = list(
        (DeviceProfile.objects.filter(joining_date__isnull=True) | DeviceProfile.objects.filter(joining_date__lte=month_end))
        .distinct()
        .order_by("batch_time", "name")
    )

    attendance_records = Attendance.objects.filter(date__year=year, date__month=month).select_related("profile")
    attendance_by_profile = {}
    for attendance in attendance_records:
        attendance_by_profile.setdefault(attendance.profile_id, {})[attendance.date] = attendance

    header_fill = PatternFill("solid", fgColor="404040")
    header_font = Font(name="Calisto MT", color="FFFFFF", bold=True, size=12)
    batch_font = Font(name="Calisto MT", bold=True, size=12)
    data_font = Font(name="Calisto MT", bold=True, size=11)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center")
    thin = Side(style="thin", color="999999")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Style header row 2
    for col in range(1, total_cols + 1):
        cell = ws.cell(row=2, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center
        cell.border = border
        if col > fixed_count + spacer_cols:
            cell.number_format = "d-mmm"
    ws.row_dimensions[2].height = 28

    # Style spacer row 3
    for col in range(1, total_cols + 1):
        cell = ws.cell(row=3, column=col)
        cell.border = border
        cell.alignment = center
    ws.row_dimensions[3].height = 10

    sr = 1
    current_batch = None
    for profile in profiles:
        joining_date = profile.joining_date
        if joining_date and joining_date > month_end:
            continue

        batch_label = f"{profile.batch_time} TO {profile.batch_end}".strip()
        if batch_label != current_batch:
            current_batch = batch_label
            batch_row = ["", batch_label] + [""] * (total_cols - 2)
            ws.append(batch_row)
            r = ws.max_row
            for col in range(1, total_cols + 1):
                cell = ws.cell(row=r, column=col)
                cell.border = border
                cell.alignment = center
                cell.font = batch_font
            ws.row_dimensions[r].height = 20

        row = [
            sr,
            "",  # batch time shown in group row like sample
            profile.name,
            profile.student_phone or "",
            profile.parent_phone or "",
            profile.email or "",
            "",  # DOB not stored
            course_display(profile),
            current_course_display(profile),
            joining_date.strftime("%d-%m-%Y") if joining_date else "",
            "",  # END DATE not stored
        ] + [""] * spacer_cols

        for day in range(1, days_in_month + 1):
            attendance_date = date(year, month, day)
            attendance = attendance_by_profile.get(profile.id, {}).get(attendance_date)
            if joining_date and attendance_date < joining_date:
                value = ""
            elif attendance_date > today:
                value = ""
            elif attendance:
                value = "P"
            else:
                value = "A"
            row.append(value)

        ws.append(row)
        r = ws.max_row
        for col in range(1, total_cols + 1):
            cell = ws.cell(row=r, column=col)
            cell.border = border
            cell.font = data_font
            if col in (1, 2, 4, 5, 7, 10, 11):
                cell.alignment = center
            elif col in (3, 6, 8, 9):
                cell.alignment = left
            else:
                cell.alignment = center
            if col == 10 and joining_date:
                cell.number_format = "dd-mm-yyyy"
        ws.row_dimensions[r].height = 18
        sr += 1

    # Column widths to match sample feel
    widths = {
        "A": 8,
        "B": 16,
        "C": 32,
        "D": 16,
        "E": 16,
        "F": 30,
        "G": 14,
        "H": 26,
        "I": 24,
        "J": 14,
        "K": 14,
        "L": 4,
        "M": 4,
    }
    for col_letter, width in widths.items():
        ws.column_dimensions[col_letter].width = width
    for col in range(fixed_count + spacer_cols + 1, total_cols + 1):
        ws.column_dimensions[get_column_letter(col)].width = 6.5

    ws.freeze_panes = "N4"
    ws.sheet_view.showGridLines = False
    ws.auto_filter.ref = f"A2:{get_column_letter(total_cols)}{max(ws.max_row, 2)}"

    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f'attachment; filename="attendance-{report_month.strftime("%Y-%m")}.xlsx"'
    workbook.save(response)
    return response

