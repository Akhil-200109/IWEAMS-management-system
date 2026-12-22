from django.conf import settings
from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.generic import RedirectView

from ems_accounts.views import auth, errors, files, mailbox, public, staff, student

admin.site.site_header = admin.site.site_title = "IWEAMS data admin"

urlpatterns = [
    path("", public.home, name="home"),
    path("about/", public.about, name="about"),
    path("courses/", public.courses, name="courses"),
    path("trainers/", public.trainers, name="trainers"),
    path("contact/", public.contact, name="contact"),
    path("events/", public.events, name="events"),
    path("events/<uuid:pk>/", public.event_detail, name="event_detail"),
    path("verify/", public.verify_certificate, name="verify_lookup"),
    path("verify/<slug:code>/", public.verify_certificate, name="verify_certificate"),

    path("login/", auth.LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("signup/", auth.signup, name="signup"),
    path("verify-email/<str:token>/", auth.verify_email, name="verify_email"),
    path("resend-verification-link/", auth.resend_verification, name="resend_verification_link"),
    path("forgot-password/", auth.forgot_password, name="forgot_password"),
    path("set-password/<uidb64>/<token>/", auth.SetPasswordView.as_view(), name="password_reset_confirm"),
    path("reset-password/", auth.change_password, name="change_password"),

    path("dashboard/", student.dashboard, name="dashboard"),
    path("profile/", student.profile, name="profile"),
    path("student-dashboard/", student.upcoming, name="student_dashboard"),
    path("student-ongoing-events/", student.ongoing, name="ongoing_events"),
    path("student-expired-events/", student.expired, name="expired_events"),
    path("student-registered-events/", student.registered, name="registered_events"),
    path("events/<uuid:pk>/register/", student.register, name="register_event"),
    path("events/<uuid:pk>/cancel-registration/", student.cancel_registration, name="cancel_registration"),
    path("my-certificates/", student.certificates, name="my_certificates"),
    path("my-certificates/add/", student.add_certificate, name="add_my_certificate"),

    path("overview/", staff.overview, name="overview"),
    path("event-list/", staff.events, name="event_list"),
    path("event-list/new/", staff.edit_event, name="new_event"),
    path("event-list/<uuid:pk>/edit/", staff.edit_event, name="edit_event"),
    path("event-list/<uuid:pk>/delete/", staff.delete_event, name="delete_event"),
    path("event-list/<uuid:pk>/attendees/", staff.attendees, name="attendees"),
    path("event-list/<uuid:pk>/attendees/export/", staff.export_attendees, name="export_attendees"),
    path("event-list/<uuid:pk>/issue-certificates/", staff.issue_certificates, name="issue_certificates"),
    path("students/", staff.students, name="students"),
    path("students/<uuid:pk>/", staff.student_detail, name="student_detail"),
    path("accounts/<uuid:pk>/toggle/", staff.toggle_account, name="toggle_account"),
    path("certificate-list/", staff.certificates, name="certificate_list"),
    path("certificate-list/add/", staff.add_certificate, name="add_certificate"),
    path("staff-accounts/", staff.staff_accounts, name="staff_accounts"),
    path("contact-messages/", staff.contact_messages, name="contact_messages"),

    path("security-log/", staff.security_log, name="security_log"),

    path("files/events/<uuid:pk>/", files.event_image, name="event_image"),
    path("files/photos/<uuid:pk>/", files.profile_photo, name="profile_photo"),
    path("files/certificates/<uuid:pk>/", files.download_certificate, name="download_certificate"),
    path("files/certificates/<uuid:pk>/delete/", files.delete_certificate, name="delete_certificate"),

    # Django's own login page has no attempt limit, so the data admin uses the site's login.
    path("data-admin/login/", login_not_required(RedirectView.as_view(pattern_name="login", query_string=True))),
    path("data-admin/password_change/", RedirectView.as_view(pattern_name="change_password")),
    path("data-admin/", admin.site.urls),
]

if settings.LOCAL and not settings.EMAIL_HOST_NAME:
    urlpatterns.append(path("mailbox/", mailbox.mailbox, name="mailbox"))

handler400 = errors.bad_request
handler403 = errors.forbidden
handler404 = errors.not_found
handler500 = errors.server_error
