import csv

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import mail
from ..decorators import main_admin_only, manager_only
from ..forms import EventForm, StaffAccountForm, StaffCertificateForm, StudentFilterForm
from ..models import Certificate, ContactMessage, Event, RegisteredStudent, SecurityEvent, User
from ..security import record


def _page(request, items, size=20):
    return Paginator(items, size).get_page(request.GET.get("page"))


@manager_only
def overview(request):
    live = Event.objects.filter(status=Event.Status.PUBLISHED)
    return render(request, "staff/overview.html", {
        "students": User.objects.filter(user_type=User.Type.STUDENT, is_active=True).count(),
        "upcoming": live.upcoming().count(),
        "registrations": RegisteredStudent.objects.filter(event__starts_at__gt=timezone.now()).count(),
        "certificates": Certificate.objects.count(),
        "next_events": live.with_counts().upcoming()[:6],
    })


@manager_only
def events(request):
    q = request.GET.get("q", "").replace("\x00", "").strip()[:100]
    found = Event.objects.with_counts().order_by("-starts_at", "pk")
    if q:
        found = found.filter(title__icontains=q)
    return render(request, "staff/events.html", {"page": _page(request, found), "q": q})


@manager_only
def edit_event(request, pk=None):
    event = get_object_or_404(Event, pk=pk) if pk else None
    before = event.status if event else None
    form = EventForm(request.POST or None, request.FILES or None, instance=event)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        if event is None:
            saved.created_by = request.user
        saved.save()
        if before == Event.Status.PUBLISHED and saved.status == Event.Status.CANCELLED:
            mail.send_cancellation(saved)
            messages.success(request, "Event cancelled. Registered students are being told by email.")
        else:
            messages.success(request, "Event saved.")
        return redirect("event_list")
    return render(request, "partials/form_page.html", {
        "form": form, "heading": "Edit event" if pk else "Create an event",
        "button": "Save event" if pk else "Create event", "back": "event_list"})


@manager_only
@require_POST
def delete_event(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.registrations.exists():
        messages.error(request, "Students have registered for this event, so it can't be deleted. Edit it and set the status to Cancelled.")
    else:
        record("data", request, request.user, f"Deleted event '{event.title}'")
        event.delete()
        messages.success(request, "Event deleted. Its certificates were kept.")
    return redirect("event_list")


@manager_only
def attendees(request, pk):
    event = get_object_or_404(Event, pk=pk)
    rows = event.registrations.select_related("student").order_by("student__first_name", "student__last_name")
    started = event.starts_at <= timezone.now()
    if request.method == "POST":
        if not started:
            messages.error(request, "You can mark attendance once the event has started.")
            return redirect("attendees", pk=pk)
        present = {value for value in request.POST.getlist("present") if value.isdigit()}
        with transaction.atomic():
            rows.filter(pk__in=present).update(attended=True)
            rows.exclude(pk__in=present).update(attended=False)
        messages.success(request, "Attendance saved.")
        return redirect("attendees", pk=pk)
    issued = set(event.certificates.filter(kind=Certificate.Kind.ISSUED).values_list("student_id", flat=True))
    return render(request, "staff/attendees.html", {"event": event, "rows": rows, "issued": issued, "started": started})


@manager_only
@require_POST
def issue_certificates(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.status != Event.Status.PUBLISHED or event.ends_at > timezone.now():
        messages.error(request, "You can issue certificates after the event has ended.")
        return redirect("attendees", pk=pk)
    created = 0
    with transaction.atomic():
        for row in event.registrations.filter(attended=True).select_related("student"):
            _, new = Certificate.objects.get_or_create(
                student=row.student, event=event, kind=Certificate.Kind.ISSUED,
                defaults={"title": event.title, "description": "Certificate of participation",
                          "awarded_on": timezone.localdate(event.starts_at),
                          "recipient_name": row.student.get_full_name(), "uploaded_by": request.user},
            )
            created += new
    if created:
        messages.success(request, f"{created} certificate{'' if created == 1 else 's'} issued.")
    else:
        messages.info(request, "No new certificates to issue. Mark who attended first.")
    return redirect("attendees", pk=pk)


def _cell(value):
    """Stops spreadsheet programs running text that looks like a formula."""
    text = str(value if value is not None else "")
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@manager_only
def export_attendees(request, pk):
    event = get_object_or_404(Event, pk=pk)
    record("data", request, request.user, f"Exported attendees of '{event.title}'")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="attendees.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Name", "Roll number", "Department", "Semester", "Email", "Phone", "Attended"])
    for row in event.registrations.select_related("student"):
        s = row.student
        writer.writerow([_cell(v) for v in (
            s.get_full_name(), s.roll_no, s.department, s.semester, s.email, s.phone_number, "Yes" if row.attended else "No")])
    return response


@manager_only
def students(request):
    form = StudentFilterForm(request.GET)
    data = form.cleaned_data if form.is_valid() else {}
    found = User.objects.filter(user_type=User.Type.STUDENT).annotate(event_count=Count("registrations")).order_by("first_name", "last_name", "pk")
    if data.get("q"):
        q = data["q"]
        found = found.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q) | Q(roll_no__icontains=q))
    if data.get("department"):
        found = found.filter(department=data["department"])
    if data.get("semester"):
        found = found.filter(semester=data["semester"])
    return render(request, "staff/students.html", {"form": form, "page": _page(request, found)})


@manager_only
def student_detail(request, pk):
    student = get_object_or_404(User, pk=pk, user_type=User.Type.STUDENT)
    return render(request, "staff/student_detail.html", {
        "student": student,
        "registrations": student.registrations.select_related("event").order_by("-event__starts_at"),
        "certificates": student.certificates.select_related("uploaded_by"),
    })


@main_admin_only
@require_POST
def toggle_account(request, pk):
    account = get_object_or_404(User, pk=pk)
    if account.is_superuser:
        messages.error(request, "The main admin account can't be turned off.")
    else:
        account.is_active = not account.is_active
        account.save(update_fields=["is_active"])
        record("account", request, request.user, f"Turned {'on' if account.is_active else 'off'} {account.email}")
        messages.success(request, f"Account turned {'on' if account.is_active else 'off'}.")
    return redirect("student_detail", pk=pk) if account.is_student else redirect("staff_accounts")


@manager_only
def certificates(request):
    q = request.GET.get("q", "").replace("\x00", "").strip()[:100]
    found = Certificate.objects.select_related("student", "uploaded_by")
    if q:
        found = found.filter(Q(title__icontains=q) | Q(student__roll_no__icontains=q) | Q(student__first_name__icontains=q))
    return render(request, "staff/certificates.html", {"page": _page(request, found), "q": q})


@manager_only
def add_certificate(request):
    form = StaffCertificateForm(request.POST or None, request.FILES or None, initial={"roll_no": request.GET.get("roll_no", "")[:20]})
    if request.method == "POST":
        form.instance.uploaded_by = request.user
        if form.is_valid():
            form.save()
            messages.success(request, "Certificate added to the student's account.")
            return redirect("certificate_list")
    return render(request, "partials/form_page.html", {
        "form": form, "heading": "Add a certificate for a student", "button": "Add certificate", "back": "certificate_list"})


@main_admin_only
def staff_accounts(request):
    form = StaffAccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.set_unusable_password()
        user.save()
        record("account", request, request.user, f"Invited {user.email} as {user.user_type}")
        if mail.send_password_link(request, user, invited=True):
            messages.success(request, f"Account created. {user.email} has been sent a link to set a password.")
        else:
            messages.error(request, "Account created, but the invitation email didn't send. Check the email settings, then have them use Forgot password.")
        return redirect("staff_accounts")
    return render(request, "staff/accounts.html", {"form": form, "accounts": User.objects.exclude(user_type=User.Type.STUDENT)})


@main_admin_only
def contact_messages(request):
    if request.method == "POST":
        message = get_object_or_404(ContactMessage, pk=request.POST.get("id") if request.POST.get("id", "").isdigit() else None)
        message.handled = not message.handled
        message.save(update_fields=["handled"])
        return redirect("contact_messages")
    return render(request, "staff/messages.html", {"page": _page(request, ContactMessage.objects.all())})


@main_admin_only
def security_log(request):
    kind = request.GET.get("kind", "")
    found = SecurityEvent.objects.select_related("user")
    if kind in SecurityEvent.Kind.values:
        found = found.filter(kind=kind)
    return render(request, "staff/security_log.html", {"page": _page(request, found, 50), "kinds": SecurityEvent.Kind.choices, "kind": kind})
