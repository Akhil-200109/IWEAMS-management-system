"""Attacks on the site. Each test tries something a hacker would and expects it to fail."""
import re
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from .models import Certificate, Event, RegisteredStudent, User
from .tests import FAST, PASSWORD, Base, picture

ATTACKS = ["' OR 1=1 --", "'; DROP TABLE ems_accounts_user; --", "<script>alert(1)</script>", '"><img src=x onerror=alert(1)>', "{{7*7}}", "%00", "\x00"]


class PasswordStorageTests(Base):
    def test_passwords_use_argon2_and_old_hashes_upgrade(self):
        self.assertTrue(self.asha.password.startswith("argon2$argon2id$"), self.asha.password[:20])
        from django.contrib.auth.hashers import make_password
        User.objects.filter(pk=self.asha.pk).update(password=make_password(PASSWORD, hasher="pbkdf2_sha256"))
        self.client.post(self.url("login"), {"username": "asha@test.in", "password": PASSWORD})
        self.asha.refresh_from_db()
        self.assertTrue(self.asha.password.startswith("argon2$"))


@FAST
class AttackTests(Base):
    def signup(self, **extra):
        return self.client.post(self.url("signup"), {
            "first_name": "V", "last_name": "", "email": "victim@test.in", "roll_no": "ABC22CS111", "department": "CSE", "semester": "1",
            "phone_number": "", "password1": PASSWORD, "password2": PASSWORD, **extra})

    def test_injection_strings_are_harmless(self):
        self.login(self.admin)
        for text in ATTACKS:
            for name, key in (("events", "q"), ("events", "category"), ("events", "page"), ("event_list", "q"), ("students", "q"),
                              ("students", "department"), ("certificate_list", "q"), ("verify_lookup", "code")):
                response = self.client.get(self.url(name), {key: text})
                self.assertEqual(response.status_code, 200, (name, text))
                self.assertNotContains(response, "<script>alert")
                self.assertNotContains(response, "<img src=x")
        self.client.logout()
        for text in ATTACKS:
            self.assertIn(self.client.post(self.url("login"), {"username": text, "password": text}).status_code, (200, 429))
        self.assertEqual(User.objects.count(), 4)

    def test_stored_html_is_shown_as_text(self):
        bad = "<script>alert(1)</script>"
        event = self.new_event(bad, 2)
        Event.objects.filter(pk=event.pk).update(description=bad, venue=bad)
        User.objects.filter(pk=self.asha.pk).update(first_name=bad, address=bad)
        RegisteredStudent.objects.create(student=self.asha, event=event)
        Certificate.objects.create(student=self.asha, title=bad, description=bad, recipient_name=bad, kind="issued")
        self.login(self.admin)
        for name, args in (("home", []), ("event_detail", [event.pk]), ("attendees", [event.pk]), ("students", []),
                           ("student_detail", [self.asha.pk]), ("certificate_list", []), ("event_list", [])):
            self.assertNotContains(self.client.get(self.url(name, *args)), "<script>alert")

    def test_account_cannot_be_planted_on_someone_elses_email(self):
        # The attacker signs up with the victim's address and hopes the victim presses Confirm.
        self.signup()
        link = re.search(r"http://testserver(\S+)", mail.outbox[-1].body)[1]
        self.client.post(link)
        self.assertFalse(User.objects.get(email="victim@test.in").email_verified)
        self.client.post(link, {"password": "guess"})
        self.assertFalse(User.objects.get(email="victim@test.in").email_verified)
        self.client.post(link, {"password": PASSWORD})
        self.assertTrue(User.objects.get(email="victim@test.in").email_verified)

    def test_email_and_roll_number_share_one_login_limit(self):
        codes = [self.client.post(self.url("login"), {"username": name, "password": "x"}).status_code
                 for name in ["asha@test.in", "ABC20CS001"] * 3]
        self.assertEqual(codes[-1], 429, codes)

    def test_registering_repeatedly_cannot_flood_email(self):
        self.login(self.asha)
        for _ in range(40):
            self.client.post(self.url("register_event", self.event.pk))
            self.client.post(self.url("cancel_registration", self.event.pk))
        self.assertLessEqual(len(mail.outbox), 20)

    def test_uploads_are_limited(self):
        self.login(self.asha)
        codes = [self.client.post(self.url("add_my_certificate"), {"title": "x", "file": SimpleUploadedFile("a.png", picture())}).status_code
                 for _ in range(21)]
        self.assertEqual(codes[-1], 429)

    @override_settings(UPLOAD_QUOTA_BYTES=10)
    def test_uploads_cannot_fill_the_disk(self):
        self.login(self.asha)
        for _ in range(2):
            response = self.client.post(self.url("add_my_certificate"), {"title": "x", "file": SimpleUploadedFile("a.png", picture())})
        self.assertContains(response, "storage is full")

    def test_forgot_password_takes_the_same_time_for_everyone(self):
        sent = []
        with mock.patch("ems_accounts.mail.send_mail", side_effect=lambda *a, **k: sent.append(1)):
            from django.test import RequestFactory
            from .views import auth
            request = RequestFactory().post("/forgot-password/", {"email": "asha@test.in"})
            request.session = {}
            request._messages = mock.Mock()
            response = auth.forgot_password(request)
            self.assertEqual(sent, [], "Mail must go out after the reply, or the delay shows who has an account")
            with mock.patch("django.http.response.signals.request_finished.send"):  # Keeps the test's database open.
                response.close()
            self.assertEqual(sent, [1])

    def test_other_websites_cannot_read_pages(self):
        response = self.client.get(self.url("events"), headers={"origin": "https://evil.example"})
        self.assertFalse([name for name in response.headers if name.lower().startswith("access-control")])
        response = self.client.options(self.url("login"), headers={"origin": "https://evil.example", "access-control-request-method": "POST"})
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    @override_settings(SIGNUP_EMAIL_DOMAINS=["college.ac.in"])
    def test_signup_can_be_limited_to_college_email(self):
        self.signup()
        self.signup(email="x@evil-college.ac.in", roll_no="ABC22CS112")
        self.assertFalse(User.objects.filter(email__contains="victim").exists() or User.objects.filter(email__contains="evil").exists())
        self.signup(email="me@college.ac.in")
        self.assertTrue(User.objects.filter(email="me@college.ac.in").exists())

    def test_reset_link_expires(self):
        self.client.post(self.url("forgot_password"), {"email": "asha@test.in"})
        link = re.search(r"http://testserver(\S+)", mail.outbox[-1].body)[1]
        from datetime import datetime
        later = datetime.now() + timedelta(minutes=61)
        with mock.patch("django.contrib.auth.tokens.PasswordResetTokenGenerator._now", return_value=later):
            self.assertContains(self.client.get(link), "expired")
        self.assertEqual(self.client.get(link).status_code, 302)

    def test_suspicious_activity_is_recorded_and_reported(self):
        from .models import SecurityEvent
        for _ in range(6):
            self.client.post(self.url("login"), {"username": "admin@test.in", "password": "hunter2-secret"})
        self.client.post(self.url("login"), {"username": "my-real-password", "password": "x"})
        self.login(self.asha)
        self.client.get(self.url("overview"))
        kinds = set(SecurityEvent.objects.values_list("kind", flat=True))
        self.assertLessEqual({"login_failed", "limit_reached", "access_denied"}, kinds)
        stored = " ".join(f"{e.detail} {e.user}" for e in SecurityEvent.objects.all())
        self.assertNotIn("hunter2", stored)
        self.assertNotIn("my-real-password", stored, "People sometimes type a password in the name box")
        self.assertEqual([m.to for m in mail.outbox if "Security alert" in m.subject], [["admin@test.in"]])
        self.assertEqual(self.client.get(self.url("security_log")).status_code, 403)
        self.login(self.admin)
        self.assertContains(self.client.get(self.url("security_log")), "Failed login")

    def test_old_security_records_are_removed(self):
        from .models import SecurityEvent
        old = SecurityEvent.objects.create(kind="login_failed")
        SecurityEvent.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=200))
        self.client.post(self.url("login"), {"username": "asha@test.in", "password": "x"})
        self.assertFalse(SecurityEvent.objects.filter(pk=old.pk).exists())


class LiveSettingsTests(SimpleTestCase):
    """Starts the settings the way a live site does."""

    good = {"IWEAMS_ENV": "production", "SECRET_KEY": "k8Jw2-" * 10 + "aZ91xQ", "ALLOWED_HOSTS": "x.example.com", "SMTP_HOST": "h", "SMTP_USER": "u", "SMTP_PASSWORD": "p"}

    def start(self, code="", **change):
        env = {**self.good, **change, "PATH": "/usr/bin:/bin", "DJANGO_SETTINGS_MODULE": "iweams.settings"}
        result = subprocess.run([sys.executable, "-c", f"import django; django.setup(); from django.conf import settings as s\n{code}"],
                                env=env, cwd=settings.BASE_DIR, capture_output=True, text=True)
        return result.returncode, result.stdout + result.stderr

    def test_safe_live_settings(self):
        code, out = self.start("print(s.DEBUG, s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, s.SECURE_SSL_REDIRECT, s.SECURE_HSTS_SECONDS > 0)", DEBUG="1")
        self.assertEqual((code, out.strip()), (0, "False True True True True"))

    def test_unsafe_live_settings_stop_the_site(self):
        for change in ({"SECRET_KEY": "changeme"}, {"SECRET_KEY": "a" * 60}, {"ALLOWED_HOSTS": "*"}, {"ALLOWED_HOSTS": ".example.com"},
                       {"SMTP_HOST": " "}, {"IWEAMS_ENV": "prod"}):
            code, out = self.start(**change)
            self.assertNotEqual(code, 0, change)
            self.assertIn("ImproperlyConfigured", out)

    def test_uploads_are_private_on_disk(self):
        self.assertEqual(settings.FILE_UPLOAD_PERMISSIONS, 0o600)
        self.assertEqual(settings.FILE_UPLOAD_DIRECTORY_PERMISSIONS, 0o700)
        self.assertFalse(Path(settings.MEDIA_ROOT).resolve().is_relative_to(Path(settings.STATIC_ROOT).resolve()))
