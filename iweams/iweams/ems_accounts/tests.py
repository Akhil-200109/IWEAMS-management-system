import io
import re
import tempfile
import threading
from datetime import timedelta
from pathlib import Path

from django.contrib.staticfiles import finders
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import URLPattern, get_resolver, reverse
from django.utils import timezone
from PIL import Image

from .models import Certificate, ContactMessage, Event, RegisteredStudent, User

PASSWORD = "Blue-Kettle-4917"
FAST = override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"], MEDIA_ROOT=tempfile.mkdtemp(prefix="iweams-test-")
)


def picture(kind="PNG", size=(30, 20)):
    out = io.BytesIO()
    Image.new("RGB", size, "red").save(out, kind)
    return out.getvalue()


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        make = User.objects.create_user
        cls.admin = User.objects.create_superuser("admin@test.in", PASSWORD, first_name="Main")
        cls.faculty = make("fac@test.in", PASSWORD, first_name="Fac", user_type="faculty", email_verified=True)
        cls.asha = make("asha@test.in", PASSWORD, first_name="Asha", last_name="K", roll_no="abc20cs001", department="CSE", semester=6, email_verified=True)
        cls.binu = make("binu@test.in", PASSWORD, first_name="Binu", roll_no="ABC20EC002", department="ECE", semester=4, email_verified=True)
        cls.event = cls.new_event("Workshop", 3)
        cls.past = cls.new_event("Old seminar", -3)
        cls.draft = cls.new_event("Secret draft", 3, status="draft")

    @classmethod
    def new_event(cls, title, days, **extra):
        start = timezone.now() + timedelta(days=days)
        return Event.objects.create(title=title, description="About it", category="workshop", venue="Lab",
                                    starts_at=start, ends_at=start + timedelta(hours=2), created_by=cls.faculty, **extra)

    def url(self, name, *args):
        return reverse(name, args=args)

    def login(self, user):
        self.client.force_login(user)


@FAST
class AccountTests(Base):
    form = {"first_name": "New", "last_name": "Student", "email": "New@Test.in", "roll_no": "abc21cs009", "department": "CSE",
            "semester": "3", "phone_number": "", "password1": PASSWORD, "password2": PASSWORD}

    def link(self):
        return re.search(r"http://testserver(\S+)", mail.outbox[-1].body)[1]

    def test_signup_verify_login(self):
        self.assertContains(self.client.post(self.url("signup"), self.form), "Check your email")
        user = User.objects.get(email="new@test.in")
        self.assertEqual((user.roll_no, user.user_type, user.is_staff, user.email_verified), ("ABC21CS009", "student", False, False))
        login = {"username": "abc21cs009", "password": PASSWORD}
        self.assertContains(self.client.post(self.url("login"), login), "Confirm your email address")
        link = self.link()
        self.client.get(link)
        user.refresh_from_db()
        self.assertFalse(user.email_verified, "Only the button may confirm, not opening the link")
        self.assertRedirects(self.client.post(link, {"password": PASSWORD}), self.url("login"))
        self.assertRedirects(self.client.post(self.url("login"), login), self.url("dashboard"), target_status_code=302)

    def test_signup_cannot_grant_privileges(self):
        self.client.post(self.url("signup"), {**self.form, "user_type": "admin", "is_superuser": "on", "is_staff": "on", "email_verified": "on"})
        user = User.objects.get(email="new@test.in")
        self.assertFalse(user.is_staff or user.is_superuser or user.email_verified or user.is_manager)

    def test_signup_rejects_duplicates_and_weak_passwords(self):
        for change in ({"email": "ASHA@test.in"}, {"roll_no": "abc20CS001"}, {"password1": "password", "password2": "password"}, {"roll_no": "<b>"}, {"department": ""}):
            response = self.client.post(self.url("signup"), {**self.form, **change})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors, change)

    def test_bad_verification_link(self):
        self.assertEqual(self.client.get(self.url("verify_email", "made-up:link")).status_code, 400)

    def test_login_with_email_any_case_and_wrong_password(self):
        self.assertEqual(self.client.post(self.url("login"), {"username": "ASHA@test.in", "password": PASSWORD}).status_code, 302)
        self.client.logout()
        wrong = self.client.post(self.url("login"), {"username": "asha@test.in", "password": "x"})
        unknown = self.client.post(self.url("login"), {"username": "nobody@test.in", "password": "x"})
        self.assertEqual(wrong.context["form"].non_field_errors(), unknown.context["form"].non_field_errors())

    def test_login_attempts_are_limited(self):
        for _ in range(5):
            self.assertEqual(self.client.post(self.url("login"), {"username": "asha@test.in", "password": "x"}).status_code, 200)
        self.assertEqual(self.client.post(self.url("login"), {"username": "asha@test.in", "password": PASSWORD}).status_code, 429)
        self.assertEqual(self.client.post(self.url("login"), {"username": "binu@test.in", "password": PASSWORD}).status_code, 302)

    def test_login_ignores_outside_next(self):
        response = self.client.post(self.url("login"), {"username": "asha@test.in", "password": PASSWORD, "next": "https://evil.example/"})
        self.assertEqual(response["Location"], self.url("dashboard"))

    def test_forgot_password(self):
        page = self.client.post(self.url("forgot_password"), {"email": "nobody@test.in"}, follow=True)
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(page, "If that address belongs to an account")
        page = self.client.post(self.url("forgot_password"), {"email": "asha@test.in"}, follow=True)
        self.assertContains(page, "If that address belongs to an account")
        link = self.link()
        form_url = self.client.get(link)["Location"]
        new = "Green-Ladder-8820"
        self.assertRedirects(self.client.post(form_url, {"new_password1": new, "new_password2": new}), self.url("login"))
        self.asha.refresh_from_db()
        self.assertTrue(self.asha.check_password(new))
        self.assertContains(self.client.get(link), "expired or was already used")

    def test_forgot_password_limit(self):
        codes = [self.client.post(self.url("forgot_password"), {"email": "asha@test.in"}).status_code for _ in range(4)]
        self.assertEqual(codes, [302, 302, 302, 429])

    def test_change_password_logs_out_other_devices(self):
        other = Client()
        other.force_login(self.asha)
        self.login(self.asha)
        new = "Green-Ladder-8820"
        self.client.post(self.url("change_password"), {"old_password": PASSWORD, "new_password1": new, "new_password2": new})
        self.assertEqual(self.client.get(self.url("student_dashboard")).status_code, 200)
        self.assertEqual(other.get(self.url("student_dashboard")).status_code, 302)

    def test_profile_ignores_protected_fields_and_cleans_photo(self):
        self.login(self.asha)
        data = {"first_name": "Asha", "last_name": "K", "department": "CSE", "semester": "7", "email": "x@x.in", "roll_no": "HACK00",
                "user_type": "admin", "profile_photo": SimpleUploadedFile("me.png", picture())}
        self.assertRedirects(self.client.post(self.url("profile"), data), self.url("profile"))
        self.asha.refresh_from_db()
        self.assertEqual((self.asha.semester, self.asha.email, self.asha.roll_no, self.asha.user_type), (7, "asha@test.in", "ABC20CS001", "student"))
        first = Path(self.asha.profile_photo.path)
        self.assertTrue(first.name.endswith(".jpg"))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url("profile"), {**data, "profile_photo": SimpleUploadedFile("b.png", picture())})
        self.assertFalse(first.exists(), "The replaced photo should be deleted")
        response = self.client.post(self.url("profile"), {**data, "profile_photo": SimpleUploadedFile("x.png", b"<svg onload=alert(1)>")})
        self.assertContains(response, "readable JPG")
        self.assertEqual(self.client.get(self.url("profile_photo", self.asha.pk)).status_code, 200)
        self.login(self.binu)
        self.assertEqual(self.client.get(self.url("profile_photo", self.asha.pk)).status_code, 404)

    def test_picture_can_be_removed(self):
        self.login(self.asha)
        data = {"first_name": "Asha", "department": "CSE", "semester": "7"}
        self.client.post(self.url("profile"), {**data, "profile_photo": SimpleUploadedFile("me.png", picture())})
        self.assertContains(self.client.get(self.url("profile")), "Remove the current picture")
        self.client.post(self.url("profile"), {**data, "profile_photo-clear": "on"})
        self.asha.refresh_from_db()
        self.assertFalse(self.asha.profile_photo)

    def test_disabled_account_is_logged_out(self):
        self.login(self.asha)
        User.objects.filter(pk=self.asha.pk).update(is_active=False)
        self.assertEqual(self.client.get(self.url("student_dashboard")).status_code, 302)


@FAST
class AccessTests(Base):
    PUBLIC = {"home", "about", "courses", "trainers", "contact", "events", "event_detail", "verify_lookup", "verify_certificate",
              "login", "logout", "signup", "verify_email", "resend_verification_link", "forgot_password", "password_reset_confirm",
              "event_image", "mailbox"}
    STUDENT = {"student_dashboard", "ongoing_events", "expired_events", "registered_events", "register_event", "cancel_registration",
               "my_certificates", "add_my_certificate"}
    MANAGER = {"overview", "event_list", "new_event", "edit_event", "delete_event", "attendees", "export_attendees", "issue_certificates",
               "students", "student_detail", "certificate_list", "add_certificate"}
    MAIN_ADMIN = {"toggle_account", "staff_accounts", "contact_messages", "security_log"}
    ANYONE_SIGNED_IN = {"dashboard", "profile", "change_password", "profile_photo", "download_certificate", "delete_certificate"}

    def urls(self):
        for item in get_resolver().url_patterns:
            if isinstance(item, URLPattern) and item.name:
                names = item.pattern.converters
                args = ["x" if name in ("token", "code", "uidb64") else self.event.pk for name in names]
                yield item.name, reverse(item.name, args=args)

    def test_every_page_has_the_right_access(self):
        groups = [self.PUBLIC, self.STUDENT, self.MANAGER, self.MAIN_ADMIN, self.ANYONE_SIGNED_IN]
        self.assertEqual({name for name, _ in self.urls()} - set().union(*groups), set(), "A new page needs an access rule")
        for name, url in self.urls():
            if name in self.PUBLIC:
                continue
            for method in (self.client.get, self.client.post):
                self.client.logout()
                self.assertIn(self.url("login"), method(url).headers.get("Location", ""), f"{name} is open to visitors")
                for user, blocked in ((self.asha, self.MANAGER | self.MAIN_ADMIN), (self.faculty, self.STUDENT | self.MAIN_ADMIN)):
                    if name in blocked:
                        self.login(user)
                        self.assertEqual(method(url).status_code, 403, f"{user.first_name} reached {name}")

    def test_all_pages_open_for_their_owners(self):
        for user, names in ((self.asha, self.STUDENT), (self.faculty, self.MANAGER), (self.admin, self.MANAGER | self.MAIN_ADMIN)):
            self.login(user)
            for name, url in self.urls():
                if name in names or name in {"home", "about", "courses", "trainers", "contact", "events", "event_detail", "profile", "change_password"}:
                    expected = {200, 405} | ({404} if name == "student_detail" else set())
                    self.assertIn(self.client.get(url).status_code, expected, name)

    def test_changes_need_post(self):
        self.login(self.faculty)
        self.assertEqual(self.client.get(self.url("delete_event", self.event.pk)).status_code, 405)
        self.assertEqual(self.client.get(self.url("logout")).status_code, 405)

    def test_changes_need_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.asha)
        response = client.post(self.url("register_event", self.event.pk))
        self.assertContains(response, "This form has expired", status_code=403)

    def test_error_pages(self):
        self.assertContains(self.client.get("/no-such-page/"), "no page here", status_code=404)
        self.login(self.asha)
        self.assertContains(self.client.get(self.url("overview")), "can&#x27;t open this page", status_code=403)
        with self.assertLogs("django.request", "ERROR"):
            self.client.raise_request_exception = False
            from unittest import mock
            with mock.patch("ems_accounts.views.public.Course.objects.all", side_effect=RuntimeError):
                response = self.client.get(self.url("courses"))
        self.assertContains(response, "Something went wrong", status_code=500)
        self.assertNotContains(response, "RuntimeError", status_code=500)

    def test_oversized_requests_are_refused(self):
        self.assertEqual(self.client.post(self.url("contact"), CONTENT_LENGTH=str(50 * 1024 * 1024)).status_code, 413)

    def test_security_headers(self):
        self.login(self.asha)
        headers = self.client.get(self.url("student_dashboard")).headers
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertNotIn("unsafe", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", headers["Cache-Control"])

    def test_templates_follow_the_content_policy(self):
        for path in (Path(__file__).parent.parent / "templates").rglob("*.html"):
            self.assertIsNone(re.search(r"\sstyle=|\son\w+=|<style|<script(?! src)|javascript:", path.read_text()), path)
        self.assertTrue(finders.find("css/site.css"))

    def test_data_admin_uses_the_limited_login(self):
        self.assertRedirects(self.client.get("/data-admin/login/?next=/data-admin/"), "/login/?next=/data-admin/")
        self.login(self.faculty)
        self.assertEqual(self.client.get("/data-admin/").status_code, 302)
        self.login(self.admin)
        self.assertEqual(self.client.get("/data-admin/ems_accounts/course/add/").status_code, 200)


@FAST
class EventTests(Base):
    def form(self, **extra):
        start = timezone.localtime() + timedelta(days=5)
        return {"title": "Quiz", "category": "technical", "description": "Fun", "venue": "Hall", "status": "published",
                "starts_at": start.strftime("%Y-%m-%dT%H:%M"), "ends_at": (start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"), **extra}

    def test_create_edit_delete(self):
        self.login(self.faculty)
        data = self.form(image=SimpleUploadedFile("a.jpg", picture("JPEG")), link="https://example.com", capacity="5")
        self.assertRedirects(self.client.post(self.url("new_event"), data), self.url("event_list"))
        event = Event.objects.get(title="Quiz")
        self.assertEqual(event.created_by, self.faculty)
        self.assertEqual(self.client.get(self.url("event_image", event.pk)).headers["Content-Type"], "image/jpeg")
        self.client.post(self.url("edit_event", event.pk), self.form(title="Big quiz"))
        event.refresh_from_db()
        self.assertEqual(event.title, "Big quiz")
        self.assertTrue(event.image)
        self.client.post(self.url("delete_event", event.pk))
        self.assertFalse(Event.objects.filter(pk=event.pk).exists())

    def test_bad_event_values(self):
        self.login(self.faculty)
        early = (timezone.localtime() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        for change in ({"ends_at": early}, {"link": "javascript:alert(1)"}, {"capacity": "0"}, {"title": ""}, {"image": SimpleUploadedFile("a.jpg", b"nope")}):
            response = self.client.post(self.url("new_event"), self.form(**change))
            self.assertEqual(response.status_code, 200, change)
            self.assertTrue(response.context["form"].errors, change)

    def test_drafts_are_hidden(self):
        self.assertEqual(self.client.get(self.draft.get_absolute_url()).status_code, 404)
        self.assertNotContains(self.client.get(self.url("events")), "Secret draft")
        self.login(self.asha)
        self.assertNotContains(self.client.get(self.url("student_dashboard")), "Secret draft")
        self.assertEqual(self.client.post(self.url("register_event", self.draft.pk)).status_code, 404)
        self.login(self.faculty)
        self.assertEqual(self.client.get(self.draft.get_absolute_url()).status_code, 200)

    def test_register_and_cancel(self):
        self.login(self.asha)
        for _ in range(2):
            self.client.post(self.url("register_event", self.event.pk))
        self.assertEqual(self.event.registrations.count(), 1)
        self.assertEqual([m.subject for m in mail.outbox], ["You're registered: Workshop"])
        self.assertContains(self.client.get(self.url("registered_events")), "Workshop")
        self.client.post(self.url("cancel_registration", self.event.pk))
        self.assertEqual(self.event.registrations.count(), 0)

    def test_closed_events(self):
        full = self.new_event("Full", 2, capacity=1)
        RegisteredStudent.objects.create(student=self.binu, event=full)
        cancelled = self.new_event("Off", 2, status="cancelled")
        self.login(self.asha)
        for event in (full, cancelled, self.past):
            self.client.post(self.url("register_event", event.pk))
            self.assertFalse(event.registrations.filter(student=self.asha).exists(), event.title)
        RegisteredStudent.objects.create(student=self.asha, event=self.past)
        self.client.post(self.url("cancel_registration", self.past.pk))
        self.assertEqual(self.past.registrations.count(), 1)

    def test_registration_survives_mail_failure(self):
        from unittest import mock
        self.login(self.asha)
        with mock.patch("ems_accounts.mail.send_mail", side_effect=OSError), self.assertLogs("ems_accounts.mail", "ERROR"):
            self.assertEqual(self.client.post(self.url("register_event", self.event.pk)).status_code, 302)
        self.assertEqual(self.event.registrations.count(), 1)

    def test_recommendations(self):
        mine = self.new_event("For CSE", 4, target_department="CSE")
        self.new_event("For ECE", 4, target_department="ECE")
        self.new_event("For CSE sem 2", 4, target_department="CSE", target_semester=2)
        self.login(self.asha)
        self.assertEqual(self.client.get(self.url("student_dashboard")).context["recommended"], [mine])

    def test_cancelling_tells_students_and_event_with_students_stays(self):
        RegisteredStudent.objects.create(student=self.asha, event=self.event)
        self.login(self.faculty)
        self.client.post(self.url("delete_event", self.event.pk))
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.client.post(self.url("edit_event", self.event.pk), self.form(status="cancelled"))
        self.assertEqual(mail.outbox[0].to, ["asha@test.in"])

    def test_event_list_filters(self):
        page = self.client.get(self.url("events"), {"q": "work", "category": "workshop"})
        self.assertContains(page, "Workshop")
        self.assertContains(self.client.get(self.url("events"), {"when": "expired"}), "Old seminar")
        for query in ({"when": "drop table"}, {"page": "999"}, {"page": "x"}, {"q": "<script>alert(1)</script>"}):
            response = self.client.get(self.url("events"), query)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "<script>alert")


@FAST
class CertificateTests(Base):
    def upload(self, name, data):
        return self.client.post(self.url("add_my_certificate"), {"title": "Hackathon", "file": SimpleUploadedFile(name, data)})

    def test_upload_download_and_privacy(self):
        self.login(self.asha)
        self.assertEqual(self.upload("my cert.pdf", b"%PDF-1.4 test").status_code, 302)
        item = Certificate.objects.get()
        self.assertEqual((item.student, item.uploaded_by), (self.asha, self.asha))
        response = self.client.get(self.url("download_certificate", item.pk))
        self.assertIn('attachment; filename="hackathon.pdf"', response["Content-Disposition"])
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 test")
        self.login(self.binu)
        self.assertEqual(self.client.get(self.url("download_certificate", item.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url("delete_certificate", item.pk)).status_code, 404)
        self.login(self.asha)
        path = Path(item.file.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url("delete_certificate", item.pk))
        self.assertFalse(Certificate.objects.exists() or path.exists())

    def test_unsafe_uploads_are_refused(self):
        self.login(self.asha)
        for name, data in (("a.pdf", b"<html>"), ("a.html", b"%PDF-1.4"), ("a.png", b"%PDF-1.4"), ("a.exe", b"MZ"),
                           ("a.webp", picture("WEBP")), ("big.pdf", b"%PDF-" + b"0" * (5 * 1024 * 1024))):
            self.assertEqual(self.upload(name, data).status_code, 200, name)
        self.assertFalse(Certificate.objects.exists())
        self.assertEqual(self.upload("ok.jpeg", picture("JPEG")).status_code, 302)

    def test_attendance_issue_and_check(self):
        for student in (self.asha, self.binu):
            RegisteredStudent.objects.create(student=student, event=self.past)
        row = self.past.registrations.get(student=self.asha)
        self.login(self.faculty)
        self.client.post(self.url("attendees", self.past.pk), {"present": [row.pk, "junk"]})
        for _ in range(2):
            self.client.post(self.url("issue_certificates", self.past.pk))
        item = Certificate.objects.get()
        self.assertEqual(item.student, self.asha)
        self.client.logout()
        self.assertContains(self.client.get(self.url("verify_certificate", item.code)), "Asha K")
        self.assertContains(self.client.get(self.url("verify_lookup"), {"code": "0" * 16}), "No certificate has this number")
        self.login(self.asha)
        self.assertTrue(self.client.get(self.url("download_certificate", item.pk)).content.startswith(b"%PDF-"))
        self.client.post(self.url("delete_certificate", item.pk))
        self.assertTrue(Certificate.objects.filter(pk=item.pk).exists(), "Students can't delete issued certificates")
        self.past.registrations.all().delete()
        self.login(self.faculty)
        self.client.post(self.url("delete_event", self.past.pk))
        item.refresh_from_db()
        self.assertEqual((item.event, item.title), (None, "Old seminar"))

    def test_no_certificates_before_the_end(self):
        RegisteredStudent.objects.create(student=self.asha, event=self.event, attended=True)
        self.login(self.faculty)
        self.client.post(self.url("issue_certificates", self.event.pk))
        self.assertFalse(Certificate.objects.exists())

    def test_certificate_with_unusual_names(self):
        from .certificates import participation_pdf
        item = Certificate(title="C++ & <b>\u0d2e\u0d32</b> " * 6, recipient_name="\u0d06\u0d36 <para>", awarded_on=timezone.localdate())
        self.assertTrue(participation_pdf(item, "https://x.in/verify/1/").startswith(b"%PDF-"))

    def test_faculty_adds_for_student(self):
        self.login(self.faculty)
        data = {"roll_no": "abc20cs001", "title": "Prize", "file": SimpleUploadedFile("p.pdf", b"%PDF-1.4")}
        self.assertEqual(self.client.post(self.url("add_certificate"), data).status_code, 302)
        self.assertEqual(self.asha.certificates.get().uploaded_by, self.faculty)
        data["file"] = SimpleUploadedFile("p.pdf", b"%PDF-1.4")
        self.assertContains(self.client.post(self.url("add_certificate"), {**data, "roll_no": "NOPE999"}), "No student has this roll number")


@FAST
class StaffTests(Base):
    def test_student_filters(self):
        self.login(self.faculty)
        page = self.client.get(self.url("students"), {"department": "CSE", "semester": "6"})
        self.assertContains(page, "ABC20CS001")
        self.assertNotContains(page, "ABC20EC002")

    def test_export_blocks_formulas(self):
        User.objects.filter(pk=self.asha.pk).update(first_name="=HYPERLINK(1)")
        RegisteredStudent.objects.create(student=self.asha, event=self.event)
        self.login(self.faculty)
        self.assertIn("'=HYPERLINK(1)", self.client.get(self.url("export_attendees", self.event.pk)).content.decode())

    def test_invite_staff(self):
        self.login(self.admin)
        self.client.post(self.url("staff_accounts"), {"first_name": "Dev", "email": "Dev@test.in", "user_type": "faculty", "is_superuser": "on"})
        user = User.objects.get(email="dev@test.in")
        self.assertFalse(user.is_superuser or user.has_usable_password())
        client = Client()
        form_url = client.get(re.search(r"http://testserver(\S+)", mail.outbox[0].body)[1])["Location"]
        client.post(form_url, {"new_password1": PASSWORD, "new_password2": PASSWORD})
        client.post(self.url("login"), {"username": "dev@test.in", "password": PASSWORD})
        self.assertEqual(client.get(self.url("overview")).status_code, 200)

    def test_main_admin_cannot_be_turned_off(self):
        self.login(self.admin)
        self.client.post(self.url("toggle_account", self.admin.pk))
        self.client.post(self.url("toggle_account", self.asha.pk))
        self.admin.refresh_from_db()
        self.asha.refresh_from_db()
        self.assertEqual((self.admin.is_active, self.asha.is_active), (True, False))

    def test_contact(self):
        data = {"name": "Visitor", "email": "v@test.in", "message": "Hello <script>x</script>"}
        self.client.post(self.url("contact"), {**data, "website": "spam"})
        self.assertEqual(ContactMessage.objects.count(), 0)
        self.client.post(self.url("contact"), data)
        self.login(self.admin)
        page = self.client.get(self.url("contact_messages"))
        self.assertContains(page, "Hello &lt;script&gt;")
        self.client.post(self.url("contact_messages"), {"id": ContactMessage.objects.get().pk})
        self.assertTrue(ContactMessage.objects.get().handled)
        self.assertEqual(self.client.post(self.url("contact_messages"), {"id": "x"}).status_code, 404)


@FAST
class LastSeatTests(TransactionTestCase):
    def test_last_seat_goes_to_one_student(self):
        start = timezone.now() + timedelta(days=1)
        event = Event.objects.create(title="One seat", description="x", category="sports", venue="x", starts_at=start,
                                     ends_at=start + timedelta(hours=1), capacity=1)
        clients = []
        for n in range(6):
            user = User.objects.create_user(f"s{n}@test.in", PASSWORD, first_name="S", roll_no=f"ROLL{n}00", email_verified=True)
            client = Client()
            client.force_login(user)
            clients.append(client)
        codes = []

        def go(client):
            codes.append(client.post(reverse("register_event", args=[event.pk])).status_code)
            connection.close()

        threads = [threading.Thread(target=go, args=[client]) for client in clients]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        self.assertEqual(codes, [302] * 6)
        self.assertEqual(event.registrations.count(), 1)
