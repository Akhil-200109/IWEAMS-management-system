import secrets
import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from .validators import phone_validator, roll_no_validator


class Department(models.TextChoices):
    CSE = "CSE", "Computer Science & Engineering"
    ECE = "ECE", "Electronics & Communication Engineering"
    EEE = "EEE", "Electrical & Electronics Engineering"
    ME = "ME", "Mechanical Engineering"
    CE = "CE", "Civil Engineering"
    OTHER = "OTHER", "Other"


SEMESTERS = [(number, f"Semester {number}") for number in range(1, 9)]


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=email.strip().lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True, email_verified=True, user_type=User.Type.ADMIN)
        return self.create_user(email, password, **extra)


class User(AbstractUser):
    class Type(models.TextChoices):
        STUDENT = "student", "Student"
        FACULTY = "faculty", "Faculty"
        ADMIN = "admin", "Admin"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = None
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80, blank=True)
    email = models.EmailField(unique=True, error_messages={"unique": "An account with this email already exists."})
    user_type = models.CharField(max_length=10, choices=Type, default=Type.STUDENT)
    roll_no = models.CharField(
        "university roll number", max_length=20, unique=True, null=True, blank=True, validators=[roll_no_validator],
        error_messages={"unique": "An account with this roll number already exists."},
    )
    department = models.CharField(max_length=10, choices=Department, blank=True)
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS, null=True, blank=True)
    phone_number = models.CharField(max_length=16, blank=True, validators=[phone_validator])
    address = models.CharField(max_length=300, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    profile_photo = models.FileField(upload_to="profile_photos/", blank=True)
    email_verified = models.BooleanField(default=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name"]
    objects = UserManager()

    class Meta:
        ordering = ["first_name", "last_name", "email"]

    def __str__(self):
        return f"{self.get_full_name()} ({self.roll_no or self.email})"

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        self.roll_no = self.roll_no.strip().upper() if self.roll_no else None
        super().save(*args, **kwargs)

    @property
    def is_student(self):
        return self.user_type == self.Type.STUDENT

    @property
    def is_manager(self):
        """Faculty and admins run events. Only the main admin (superuser) adds staff accounts."""
        return self.user_type in {self.Type.FACULTY, self.Type.ADMIN}

    @property
    def initials(self):
        return (self.first_name[:1] + self.last_name[:1]).upper() or "?"


class EventQuerySet(models.QuerySet):
    def visible(self):
        return self.exclude(status=Event.Status.DRAFT)

    def upcoming(self):
        return self.filter(starts_at__gt=timezone.now()).order_by("starts_at")

    def ongoing(self):
        now = timezone.now()
        return self.filter(starts_at__lte=now, ends_at__gte=now).order_by("ends_at")

    def expired(self):
        return self.filter(ends_at__lt=timezone.now()).order_by("-ends_at")

    def recommended_for(self, user):
        return self.filter(
            Q(target_department=user.department) | Q(target_department=""),
            Q(target_semester=user.semester) | Q(target_semester=None),
        ).exclude(target_department="", target_semester=None)

    def with_counts(self):
        return self.annotate(seats_taken=Count("registrations"))


class Event(models.Model):
    class Status(models.TextChoices):
        PUBLISHED = "published", "Published"
        DRAFT = "draft", "Draft"
        CANCELLED = "cancelled", "Cancelled"

    class Category(models.TextChoices):
        TECHNICAL = "technical", "Technical"
        WORKSHOP = "workshop", "Workshop"
        CULTURAL = "cultural", "Cultural"
        SPORTS = "sports", "Sports"
        SEMINAR = "seminar", "Seminar"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=120)
    description = models.TextField(max_length=3000)
    category = models.CharField(max_length=12, choices=Category)
    venue = models.CharField(max_length=150)
    starts_at = models.DateTimeField("starts")
    ends_at = models.DateTimeField("ends")
    link = models.URLField("event link", blank=True, help_text="Optional website or meeting link.")
    image = models.FileField(upload_to="event_images/", blank=True)
    capacity = models.PositiveIntegerField(
        "seats", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(100000)],
        help_text="Leave empty for no limit.",
    )
    target_department = models.CharField(
        "recommend to department", max_length=10, choices=Department, blank=True,
        help_text="Anyone can register. This only decides who sees it as recommended.",
    )
    target_semester = models.PositiveSmallIntegerField("recommend to semester", choices=SEMESTERS, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.PUBLISHED)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="created_events")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = EventQuerySet.as_manager()

    class Meta:
        ordering = ["-starts_at"]
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=models.F("starts_at")), name="event_ends_after_start")]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("event_detail", args=[self.pk])

    def clean(self):
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "The event must end after it starts."})

    @property
    def period(self):
        now = timezone.now()
        if self.status == self.Status.CANCELLED:
            return "Cancelled"
        if self.starts_at > now:
            return "Upcoming"
        return "Ongoing" if self.ends_at >= now else "Expired"

    @property
    def seats_left(self):
        if self.capacity is None:
            return None
        taken = getattr(self, "seats_taken", None)
        return max(self.capacity - (self.registrations.count() if taken is None else taken), 0)

    @property
    def is_open(self):
        return self.status == self.Status.PUBLISHED and self.starts_at > timezone.now() and self.seats_left != 0


class RegisteredStudent(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="registrations")
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="registrations")
    attended = models.BooleanField(default=False)
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["registered_at"]
        constraints = [models.UniqueConstraint(fields=["student", "event"], name="one_registration_per_event")]

    def __str__(self):
        return f"{self.student} at {self.event}"


def new_certificate_code():
    return secrets.token_hex(8).upper()


class Certificate(models.Model):
    class Kind(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        ISSUED = "issued", "Issued by the college"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="certificates")
    # Deleting an event keeps its certificates, so the title and date are copied here.
    event = models.ForeignKey(Event, on_delete=models.SET_NULL, null=True, blank=True, related_name="certificates")
    title = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    awarded_on = models.DateField("date", null=True, blank=True)
    recipient_name = models.CharField(max_length=165, blank=True)
    kind = models.CharField(max_length=10, choices=Kind, default=Kind.UPLOADED)
    file = models.FileField("certificate file", upload_to="certificates/", blank=True)
    code = models.CharField(max_length=16, unique=True, default=new_certificate_code, editable=False)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["student", "event"], condition=Q(kind="issued"), name="one_issued_certificate")
        ]

    def __str__(self):
        return self.title


class Course(models.Model):
    name = models.CharField(max_length=120)
    department = models.CharField(max_length=10, choices=Department)
    duration = models.CharField(max_length=40, default="4 years")
    description = models.TextField(max_length=600)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Trainer(models.Model):
    name = models.CharField(max_length=120)
    subject = models.CharField(max_length=120)
    department = models.CharField(max_length=10, choices=Department)
    about = models.TextField(max_length=600, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ContactMessage(models.Model):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    message = models.TextField(max_length=2000)
    handled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["handled", "-created_at"]

    def __str__(self):
        return f"{self.name}, {self.created_at:%d %b %Y}"


class RateLimit(models.Model):
    key = models.CharField(max_length=64, unique=True)
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    def __str__(self):
        return f"{self.count} until {self.expires_at:%H:%M}"


class SecurityEvent(models.Model):
    class Kind(models.TextChoices):
        LOGIN = "login", "Login"
        LOGIN_FAILED = "login_failed", "Failed login"
        LIMIT_REACHED = "limit_reached", "Too many attempts"
        ACCESS_DENIED = "access_denied", "Blocked page"
        PASSWORD = "password", "Password changed"
        ACCOUNT = "account", "Account changed"
        DATA = "data", "Data exported or deleted"

    kind = models.CharField(max_length=15, choices=Kind, db_index=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    ip = models.CharField(max_length=45, blank=True)
    detail = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.created_at:%d %b %Y %H:%M}"
