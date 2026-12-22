from django.conf import settings


def site(request):
    return {
        "SITE_NAME": settings.SITE_NAME,
        "COLLEGE_NAME": settings.COLLEGE_NAME,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "SHOW_MAILBOX": settings.LOCAL and not settings.EMAIL_HOST_NAME,
    }
