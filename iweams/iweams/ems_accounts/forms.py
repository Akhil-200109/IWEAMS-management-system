from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm
from django.utils import timezone

from .models import Certificate, ContactMessage, Department, Event, SEMESTERS, User
from .validators import clean_certificate, clean_photo


class RollNumberField(forms.CharField):
    """Accepts roll numbers in any letter case."""

    def to_python(self, value):
        return super().to_python(value).upper()


class PictureInput(forms.ClearableFileInput):
    """A file box with a remove option. It leaves out the usual link, because uploads have no public address."""

    template_name = "ems_accounts/picture_input.html"
    clear_checkbox_label = "Remove the current picture"

    def __init__(self):
        super().__init__(attrs={"accept": ".jpg,.jpeg,.png,.webp"})


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Email or roll number", max_length=254,
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )
    error_messages = {
        "invalid_login": "That email or roll number and password don't match. Check both and try again.",
        "inactive": "This account is turned off. Contact the college office.",
        "unverified": "Confirm your email address before you log in. You can ask for a new link below.",
    }

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.email_verified:
            raise forms.ValidationError(self.error_messages["unverified"], code="unverified")


class SignupForm(BaseUserCreationForm):
    roll_no = RollNumberField(label="University roll number", max_length=20)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "roll_no", "department", "semester", "phone_number"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].widget.attrs.pop("autofocus", None)
        for name in ("roll_no", "department", "semester"):
            self.fields[name].required = True
        self.fields["phone_number"].required = False

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        allowed = settings.SIGNUP_EMAIL_DOMAINS
        if allowed and email.rsplit("@", 1)[1] not in allowed:
            raise forms.ValidationError(f"Use your college email address, ending in @{allowed[0]}.")
        return email


class ConfirmPasswordForm(forms.Form):
    password = forms.CharField(
        label="The password you chose when signing up", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )


class EmailForm(forms.Form):
    email = forms.EmailField(label="Email address", widget=forms.EmailInput(attrs={"autocomplete": "email"}))


class PhotoMixin:
    photo_side = 1200

    def clean_picture(self, name):
        upload = self.cleaned_data.get(name)
        if name in self.changed_data and upload:
            return clean_photo(upload, self.photo_side)
        return upload


class ProfileForm(PhotoMixin, forms.ModelForm):
    photo_side = 400

    class Meta:
        model = User
        fields = ["first_name", "last_name", "phone_number", "department", "semester", "address", "date_of_birth", "profile_photo"]
        widgets = {"date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"), "profile_photo": PictureInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.is_student:
            self.fields["department"].required = self.fields["semester"].required = True
        else:
            del self.fields["semester"]

    def clean_date_of_birth(self):
        value = self.cleaned_data["date_of_birth"]
        if value and value >= timezone.localdate():
            raise forms.ValidationError("Enter a date in the past.")
        return value

    def clean_profile_photo(self):
        return self.clean_picture("profile_photo")


class EventForm(PhotoMixin, forms.ModelForm):
    class Meta:
        model = Event
        fields = ["title", "category", "description", "venue", "starts_at", "ends_at", "capacity", "link", "image",
                  "target_department", "target_semester", "status"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            "image": PictureInput,
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["link"].assume_scheme = "https"

    def clean_link(self):
        link = self.cleaned_data["link"]
        if link and not link.startswith(("http://", "https://")):
            raise forms.ValidationError("Enter a link that starts with https://")
        return link

    def clean_image(self):
        return self.clean_picture("image")

    def clean_capacity(self):
        seats = self.cleaned_data["capacity"]
        if seats and not self.instance._state.adding:
            taken = self.instance.registrations.count()
            if seats < taken:
                raise forms.ValidationError(f"{taken} students are already registered, so keep at least {taken} seats.")
        return seats


class CertificateForm(forms.ModelForm):
    class Meta:
        model = Certificate
        fields = ["title", "description", "awarded_on", "file"]
        widgets = {"awarded_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["file"].required = True
        self.fields["file"].help_text = "PDF, JPG or PNG, up to 5 MB."
        self.fields["file"].widget = forms.FileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png"})

    def clean_file(self):
        return clean_certificate(self.cleaned_data["file"])


class StaffCertificateForm(CertificateForm):
    roll_no = RollNumberField(label="Student's roll number", max_length=20)
    field_order = ["roll_no", "title", "description", "awarded_on", "file"]

    def clean_roll_no(self):
        student = User.objects.filter(roll_no=self.cleaned_data["roll_no"], user_type=User.Type.STUDENT).first()
        if student is None:
            raise forms.ValidationError("No student has this roll number.")
        self.instance.student = student
        return student.roll_no


class ContactForm(forms.ModelForm):
    # People never see this box. Bots that fill in everything do.
    website = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))

    class Meta:
        model = ContactMessage
        fields = ["name", "email", "message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 5})}


class StaffAccountForm(forms.ModelForm):
    user_type = forms.ChoiceField(label="Role", choices=[("faculty", "Faculty"), ("admin", "Admin")])

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "user_type", "department"]

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class StudentFilterForm(forms.Form):
    q = forms.CharField(label="Name, email or roll number", required=False, max_length=100)
    department = forms.ChoiceField(choices=[("", "All departments"), *Department.choices], required=False)
    semester = forms.TypedChoiceField(choices=[("", "All semesters"), *SEMESTERS], coerce=int, empty_value=None, required=False)


class EventFilterForm(forms.Form):
    q = forms.CharField(label="Search events", required=False, max_length=100)
    category = forms.ChoiceField(choices=[("", "All categories"), *Event.Category.choices], required=False)
    when = forms.ChoiceField(
        label="When", choices=[("upcoming", "Upcoming"), ("ongoing", "Ongoing"), ("expired", "Expired")], required=False
    )
