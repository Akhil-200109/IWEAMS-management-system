from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailOrRollNumberBackend(ModelBackend):
    """Lets people log in with an email address or a university roll number."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        username = (username or kwargs.get(User.USERNAME_FIELD) or "").strip()
        if not username or password is None:
            return None
        lookup = {"email": username.lower()} if "@" in username else {"roll_no": username.upper()}
        user = User.objects.filter(**lookup).first()
        if user is None:
            User().set_password(password)  # Same work either way, so timing doesn't reveal who exists.
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
