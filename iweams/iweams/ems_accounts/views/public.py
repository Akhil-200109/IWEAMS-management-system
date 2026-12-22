from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from ..forms import ContactForm, EventFilterForm
from ..models import Certificate, Course, Event, Trainer
from ..ratelimit import client_ip, hit
from .errors import too_many


@login_not_required
def home(request):
    events = list(Event.objects.visible().exclude(status="cancelled").with_counts().upcoming()[:5])
    return render(request, "public/home.html", {"next_event": events[0] if events else None, "events": events[1:]})


@login_not_required
def about(request):
    return render(request, "public/about.html")


@login_not_required
def courses(request):
    return render(request, "public/courses.html", {"courses": Course.objects.all()})


@login_not_required
def trainers(request):
    return render(request, "public/trainers.html", {"trainers": Trainer.objects.all()})


@login_not_required
def contact(request):
    form = ContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if not hit("contact", client_ip(request), 5, 60):
            return too_many(request)
        if not form.cleaned_data["website"]:
            form.save()
        messages.success(request, "Message sent. The college office will reply by email.")
        return redirect("contact")
    return render(request, "public/contact.html", {"form": form})


@login_not_required
def events(request):
    form = EventFilterForm(request.GET)
    data = form.cleaned_data if form.is_valid() else {}
    when = data.get("when") or "upcoming"
    found = getattr(Event.objects.visible().with_counts(), when)()
    if data.get("q"):
        found = found.filter(Q(title__icontains=data["q"]) | Q(description__icontains=data["q"]) | Q(venue__icontains=data["q"]))
    if data.get("category"):
        found = found.filter(category=data["category"])
    page = Paginator(found, 9).get_page(request.GET.get("page"))
    return render(request, "public/events.html", {"form": form, "page": page, "when": when})


@login_not_required
def event_detail(request, pk):
    event = get_object_or_404(Event.objects.with_counts(), pk=pk)
    user = request.user
    if event.status == Event.Status.DRAFT and not (user.is_authenticated and user.is_manager):
        raise Http404
    registration = user.registrations.filter(event=event).first() if user.is_authenticated else None
    return render(request, "public/event_detail.html", {"event": event, "registration": registration})


@login_not_required
def verify_certificate(request, code=None):
    code = (code or request.GET.get("code", "")).replace("\x00", "").strip().upper()
    certificate = None
    if code:
        if not hit("certificate-check", client_ip(request), 60, 15):
            return too_many(request)
        certificate = Certificate.objects.filter(code=code, kind=Certificate.Kind.ISSUED).first()
    return render(request, "public/verify_certificate.html", {"code": code, "certificate": certificate})
