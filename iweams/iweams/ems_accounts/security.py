"""Records security events for the main admin, and emails them about attacks on staff accounts."""
from datetime import timedelta

from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver
from django.utils import timezone

from . import mail
from .models import SecurityEvent, User
from .ratelimit import client_ip, hit

KEEP_DAYS = 90


def find_account(name):
    """The account a login name belongs to, given an email address or a roll number."""
    name = name.replace("\x00", "").strip()[:254]
    if not name:
        return None
    lookup = {"email": name.lower()} if "@" in name else {"roll_no": name.upper()}
    return User.objects.filter(**lookup).first()


def record(kind, request=None, user=None, detail=""):
    ip = client_ip(request) if request else ""
    # A flood of attempts mustn't fill the database either.
    if not hit(f"log-{kind}", ip, 60, 60):
        return
    SecurityEvent.objects.filter(created_at__lt=timezone.now() - timedelta(days=KEEP_DAYS)).delete()
    SecurityEvent.objects.create(kind=kind, user=user, ip=ip[:45], detail=detail[:200])


def alert_if_staff(account, request):
    if account and account.is_manager and hit("staff-alert", account.pk, 1, 60):
        mail.send_alert(account, client_ip(request))


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    # The typed name is only kept when it matches an account: people sometimes type their password there.
    account = find_account(credentials.get("username") or "")
    record("login_failed", request, account, "" if account else "No matching account")


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    record("login", request, user)
