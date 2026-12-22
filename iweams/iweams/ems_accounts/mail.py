import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.mail import send_mail, send_mass_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

logger = logging.getLogger(__name__)
VERIFY_SALT = "iweams.verify-email"


def _deliver(subject, template, recipients, context):
    """Sends an email. A mail server problem is logged and never breaks the page."""
    body = render_to_string(
        f"emails/{template}.txt", {**context, "SITE_NAME": settings.SITE_NAME, "COLLEGE_NAME": settings.COLLEGE_NAME}
    )
    subject = " ".join(subject.split())
    try:
        if len(recipients) == 1:
            send_mail(subject, body, None, recipients)
        elif recipients:
            send_mass_mail([(subject, body, None, [address]) for address in recipients])
        return True
    except Exception:
        logger.exception("Could not send the '%s' email", template)
        return False


def send_verification(request, user):
    token = signing.dumps({"id": str(user.pk), "email": user.email}, salt=VERIFY_SALT)
    link = request.build_absolute_uri(reverse("verify_email", args=[token]))
    return _deliver("Confirm your email address", "verify", [user.email], {"user": user, "link": link})


def read_verification(token):
    return signing.loads(token, salt=VERIFY_SALT, max_age=settings.EMAIL_VERIFICATION_MAX_AGE)


def send_password_link(request, user, invited=False):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    path = reverse("password_reset_confirm", args=[uid, default_token_generator.make_token(user)])
    subject = f"Set up your {settings.SITE_NAME} account" if invited else "Reset your password"
    return _deliver(
        subject, "invite" if invited else "reset", [user.email],
        {"user": user, "link": request.build_absolute_uri(path)},
    )


def send_registration(request, user, event):
    link = request.build_absolute_uri(event.get_absolute_url())
    return _deliver(f"You're registered: {event.title}", "registered", [user.email],
                    {"user": user, "event": event, "link": link})


def send_alert(account, ip):
    User = type(account)
    admins = list(User.objects.filter(is_superuser=True, is_active=True).values_list("email", flat=True))
    return _deliver("Security alert: repeated failed logins", "alert", admins, {"account": account, "ip": ip})


def send_cancellation(event):
    addresses = list(event.registrations.values_list("student__email", flat=True))
    return _deliver(f"Cancelled: {event.title}", "cancelled", addresses, {"event": event})
