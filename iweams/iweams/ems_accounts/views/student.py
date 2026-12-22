from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import mail
from ..decorators import student_only
from ..forms import CertificateForm, ProfileForm
from ..models import Certificate, Event, RegisteredStudent
from ..ratelimit import hit
from .errors import too_many

MAX_UPLOADS = 50


def dashboard(request):
    return redirect("student_dashboard" if request.user.is_student else "overview")


def _mine(request):
    return set(request.user.registrations.values_list("event_id", flat=True))


@student_only
def upcoming(request):
    events = Event.objects.visible().exclude(status="cancelled").with_counts().upcoming()
    recommended = list(events.recommended_for(request.user)[:3])
    rest = events.exclude(pk__in=[event.pk for event in recommended])[:60]
    return render(request, "student/upcoming.html", {"recommended": recommended, "events": rest, "mine": _mine(request)})


@student_only
def ongoing(request):
    events = Event.objects.visible().exclude(status="cancelled").with_counts().ongoing()[:60]
    return render(request, "student/events.html", {
        "events": events, "mine": _mine(request), "heading": "Ongoing events", "empty": "Nothing is happening right now."})


@student_only
def expired(request):
    events = Event.objects.visible().exclude(status="cancelled").with_counts().expired()[:60]
    return render(request, "student/events.html", {
        "events": events, "mine": _mine(request), "heading": "Expired events", "empty": "No events have finished yet."})


@student_only
def registered(request):
    rows = request.user.registrations.select_related("event").order_by("-event__starts_at")
    return render(request, "student/registered.html", {"registrations": rows})


@student_only
@require_POST
def register(request, pk):
    # Each registration sends an email, so repeating it could use up the site's mail allowance.
    if not hit("register", request.user.pk, 20, 60):
        return too_many(request)
    with transaction.atomic():
        # Locking the event stops two students taking the last seat.
        event = get_object_or_404(Event.objects.select_for_update().visible(), pk=pk)
        if request.user.registrations.filter(event=event).exists():
            messages.info(request, "You're already registered for this event.")
            return redirect(event)
        if not event.is_open:
            messages.error(request, "Registration for this event is closed.")
            return redirect(event)
        RegisteredStudent.objects.create(student=request.user, event=event)
    if mail.send_registration(request, request.user, event):
        messages.success(request, "You're registered. A confirmation email is on its way.")
    else:
        messages.success(request, "You're registered.")
    return redirect(event)


@student_only
@require_POST
def cancel_registration(request, pk):
    registration = get_object_or_404(request.user.registrations.select_related("event"), event_id=pk)
    if registration.event.starts_at <= timezone.now():
        messages.error(request, "This event has already started, so you can't cancel.")
    else:
        registration.delete()
        messages.success(request, "Registration cancelled.")
    return redirect(registration.event)


@student_only
def certificates(request):
    return render(request, "student/certificates.html", {"certificates": request.user.certificates.select_related("uploaded_by")})


@student_only
def add_certificate(request):
    if request.user.certificates.filter(kind=Certificate.Kind.UPLOADED).count() >= MAX_UPLOADS:
        messages.error(request, f"You can keep up to {MAX_UPLOADS} uploaded certificates. Delete one to add another.")
        return redirect("my_certificates")
    form = CertificateForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if not hit("upload", request.user.pk, 20, 60):
            return too_many(request)
        form.instance.student = form.instance.uploaded_by = request.user
        if form.is_valid():
            form.save()
            messages.success(request, "Certificate added.")
            return redirect("my_certificates")
    return render(request, "partials/form_page.html", {
        "form": form, "heading": "Add a certificate", "button": "Add certificate", "back": "my_certificates"})


def profile(request):
    if request.method == "POST" and not hit("upload", request.user.pk, 20, 60):
        return too_many(request)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("profile")
    if request.method == "POST":
        request.user.refresh_from_db()  # Don't show rejected values in the page header.
    return render(request, "student/profile.html", {"form": form})
