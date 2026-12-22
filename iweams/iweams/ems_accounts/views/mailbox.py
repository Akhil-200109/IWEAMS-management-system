"""Shows emails saved on this computer. The address only exists when IWEAMS_ENV=local and no mail server is set."""
import email
from email import policy

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import render

from ..ratelimit import client_ip


@login_not_required
def mailbox(request):
    if not settings.LOCAL or client_ip(request) not in {"127.0.0.1", "::1"}:
        raise Http404
    found = []
    files = sorted(settings.SENT_EMAIL_DIR.glob("*.log"), key=lambda path: path.stat().st_mtime, reverse=True)
    for path in files[:20]:
        for part in path.read_bytes().split(b"-" * 79):
            if part.strip():
                message = email.message_from_bytes(part.strip(), policy=policy.default)
                found.append({"to": message["To"], "subject": message["Subject"], "body": message.get_content()})
    return render(request, "public/mailbox.html", {"emails": found})
