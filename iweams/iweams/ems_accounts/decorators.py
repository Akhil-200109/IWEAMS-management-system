from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def _only(test):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return login_required(wrapper)

    return decorator


student_only = _only(lambda user: user.is_student)
manager_only = _only(lambda user: user.is_manager)
main_admin_only = _only(lambda user: user.is_superuser)
