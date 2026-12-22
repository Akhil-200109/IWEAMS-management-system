from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth import update_session_auth_hash
from django.core import signing
from django.http import HttpResponseRedirect
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator

from .. import mail
from ..forms import ConfirmPasswordForm, EmailForm, LoginForm, SignupForm
from ..models import User
from ..ratelimit import clear, client_ip, hit
from ..security import alert_if_staff, find_account, record
from .errors import too_many

LINK_SENT = "If that address belongs to an account, a link is on its way. Check your inbox and spam folder."


@method_decorator(login_not_required, name="dispatch")
class LoginView(auth_views.LoginView):
    template_name = "auth/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        name = request.POST.get("username", "").strip()[:254]
        account = find_account(name)
        # Email and roll number count as one account, not two sets of attempts.
        self.limit_name = str(account.pk) if account else name
        name = self.limit_name
        ip = client_ip(request)
        # Per account and address, per account from anywhere, and per address.
        allowed = [hit("login", f"{name}|{ip}", 5, 15), hit("login-account", name, 30, 60), hit("login-ip", ip, 100, 15)]
        if not all(allowed):
            alert_if_staff(account, request)
            return too_many(request, account)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        name = self.limit_name
        clear("login", f"{name}|{client_ip(self.request)}")
        clear("login-account", name)
        return super().form_valid(form)


@login_not_required
def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignupForm(request.POST or None)
    if request.method == "POST":
        if not hit("signup", client_ip(request), 30, 60):
            return too_many(request)
        if form.is_valid():
            user = form.save()
            sent = mail.send_verification(request, user)
            return render(request, "auth/check_email.html", {"email": user.email, "sent": sent})
    return render(request, "auth/signup.html", {"form": form})


@login_not_required
def verify_email(request, token):
    try:
        data = mail.read_verification(token)
        user = User.objects.get(pk=data["id"], email=data["email"])
    except (signing.BadSignature, User.DoesNotExist):
        return render(request, "auth/link_expired.html", status=400)
    # Mail scanners open links on their own, so confirming takes a button press.
    # The password shows that whoever opened the email also made the account. Without it, someone could
    # sign up with another person's address and have them confirm it.
    form = ConfirmPasswordForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if not hit("verify", user.pk, 10, 15):
            return too_many(request, user)
        if user.check_password(form.cleaned_data["password"]):
            User.objects.filter(pk=user.pk).update(email_verified=True)
            messages.success(request, "Email confirmed. You can log in now.")
            return redirect("login")
        form.add_error("password", "That isn't the password for this account. If you didn't create it, use Forgot password to take it over.")
    return render(request, "auth/verify_email.html", {"email": user.email, "form": form})


class RedirectThenSend(HttpResponseRedirect):
    """Sends the email after the reply has gone, so a slower reply can't show which addresses have accounts."""

    def __init__(self, url, send):
        super().__init__(url)
        self.send = send

    def close(self):
        send, self.send = self.send, None
        if send:
            send()
        super().close()


def _email_form(request, scope, template, send):
    form = EmailForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        if not (hit(scope, email, 3, 15) and hit(f"{scope}-ip", client_ip(request), 20, 60)):
            return too_many(request)
        user = User.objects.filter(email=email, is_active=True).first()
        messages.success(request, LINK_SENT)
        return RedirectThenSend(reverse("login"), (lambda: send(user)) if user else None)
    return render(request, template, {"form": form})


@login_not_required
def resend_verification(request):
    def send(user):
        if not user.email_verified:
            mail.send_verification(request, user)

    return _email_form(request, "resend", "auth/resend_verification.html", send)


@login_not_required
def forgot_password(request):
    return _email_form(request, "forgot", "auth/forgot_password.html", lambda user: mail.send_password_link(request, user))


@method_decorator(login_not_required, name="dispatch")
class SetPasswordView(auth_views.PasswordResetConfirmView):
    template_name = "auth/set_password.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        # Opening the emailed link proves the address belongs to this person.
        User.objects.filter(pk=self.user.pk).update(email_verified=True)
        record("password", self.request, self.user, "Set from an emailed link")
        messages.success(self.request, "Password saved. Log in with it now.")
        return response

    def get_success_url(self):
        return reverse("login")


def change_password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST":
        if not hit("change-password", request.user.pk, 10, 15):
            return too_many(request)
        if form.is_valid():
            form.save()
            update_session_auth_hash(request, form.user)
            record("password", request, request.user, "Changed from the dashboard")
            messages.success(request, "Password changed. Other devices have been logged out.")
            return redirect("dashboard")
    return render(request, "auth/change_password.html", {"form": form})
