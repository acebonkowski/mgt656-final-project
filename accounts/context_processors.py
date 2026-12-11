"""Shared public branding for login and application templates (#162)."""
from django.conf import settings


def branding(request):
    return {
        "app_name": settings.APP_NAME,
        "app_logo_static_path": settings.APP_LOGO_STATIC_PATH,
        "app_favicon_static_path": settings.APP_FAVICON_STATIC_PATH,
    }
