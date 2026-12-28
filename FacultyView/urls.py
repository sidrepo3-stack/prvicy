from . import views
from django.urls import path
from django.views.generic import RedirectView

urlpatterns = [
    path("", views.faculty_view, name="faculty_view"),
    path("login", RedirectView.as_view(url="/login/", permanent=False)),
    path("login/", views.faculty_login, name="faculty_login"),
    path("logout", RedirectView.as_view(url="/logout/", permanent=False)),
    path("logout/", views.faculty_logout, name="faculty_logout"),
    path("add_manually", views.add_manually, name="add_manually"),
    path("export_attendance", views.export_attendance_excel, name="export_attendance"),
    path("attendance_qr.png", views.attendance_qr, name="attendance_qr"),
]
