"""Uploaded files are private. These views check who is asking before sending one."""
import mimetypes
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from ..certificates import participation_pdf
from ..models import Certificate, Event, User
from ..ratelimit import hit
from ..security import record
from .errors import too_many


def _send(file, cache, download_name=None):
    if not file:
        raise Http404
    try:
        handle = file.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    response = FileResponse(handle, content_type=kind, as_attachment=bool(download_name), filename=download_name or "")
    response["Cache-Control"] = cache
    return response


@login_not_required
def event_image(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.status == Event.Status.DRAFT and not (request.user.is_authenticated and request.user.is_manager):
        raise Http404
    return _send(event.image, "private, max-age=3600")


def profile_photo(request, pk):
    if request.user.pk != pk and not request.user.is_manager:
        raise Http404
    return _send(get_object_or_404(User, pk=pk).profile_photo, "private, no-store")


def _own_certificate(request, pk):
    certificate = get_object_or_404(Certificate, pk=pk)
    # A 404 rather than a 403, so nobody can learn which certificates exist.
    if certificate.student_id != request.user.pk and not request.user.is_manager:
        raise Http404
    return certificate


def download_certificate(request, pk):
    certificate = _own_certificate(request, pk)
    if not hit("download", request.user.pk, 120, 15):
        return too_many(request)
    name = slugify(certificate.title) or "certificate"
    if certificate.kind == Certificate.Kind.ISSUED:
        url = request.build_absolute_uri(reverse("verify_certificate", args=[certificate.code]))
        response = HttpResponse(participation_pdf(certificate, url), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
        return response
    return _send(certificate.file, "private, no-store", name + Path(certificate.file.name).suffix)


@require_POST
def delete_certificate(request, pk):
    certificate = _own_certificate(request, pk)
    if not request.user.is_manager and certificate.uploaded_by_id != request.user.pk:
        messages.error(request, "Only the college can remove a certificate it added.")
    else:
        record("data", request, request.user, f"Deleted certificate '{certificate.title}'")
        certificate.delete()
        messages.success(request, "Certificate deleted.")
    return redirect("certificate_list" if request.user.is_manager else "my_certificates")
