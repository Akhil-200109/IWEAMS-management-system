"""Request limits kept in the database, so they hold across every web worker."""
import hashlib
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import RateLimit


def client_ip(request):
    """The visitor's address. Only entries added by trusted proxies are believed."""
    count = settings.TRUSTED_PROXY_COUNT
    chain = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part.strip()]
    if count and len(chain) >= count:
        return chain[-count]
    return request.META.get("REMOTE_ADDR", "")


def _key(scope, value):
    return hashlib.sha256(f"{scope}|{value}".lower().encode()).hexdigest()


def hit(scope, value, limit, minutes):
    """Counts one attempt. Returns False once the limit is passed."""
    now = timezone.now()
    with transaction.atomic():
        RateLimit.objects.filter(expires_at__lte=now).delete()
        row, _ = RateLimit.objects.get_or_create(
            key=_key(scope, value), defaults={"expires_at": now + timedelta(minutes=minutes)}
        )
        RateLimit.objects.filter(pk=row.pk).update(count=F("count") + 1)
        row.refresh_from_db()
    return row.count <= limit


def clear(scope, value):
    RateLimit.objects.filter(key=_key(scope, value)).delete()
