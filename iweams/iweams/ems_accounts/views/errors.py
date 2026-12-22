from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render

from ..security import record


def _page(request, status, heading, detail):
    return render(request, "errors/error.html", {"status": status, "heading": heading, "detail": detail}, status=status)


@login_not_required
def bad_request(request, exception=None):
    return _page(request, 400, "That request didn't make sense", "Go back and try again.")


@login_not_required
def forbidden(request, exception=None):
    if request.user.is_authenticated:
        record("access_denied", request, request.user, request.path)
    return _page(request, 403, "You can't open this page", "Your account doesn't have access to it. If you think it should, contact the college office.")


@login_not_required
def not_found(request, exception=None):
    return _page(request, 404, "There's no page here", "The link may be old or mistyped. Try the events list or the home page.")


@login_not_required
def csrf_failure(request, reason=""):
    return _page(request, 403, "This form has expired", "Reload the page and send the form again. Cookies must be turned on.")


def too_many(request, account=None):
    record("limit_reached", request, account or (request.user if request.user.is_authenticated else None), request.path)
    return _page(request, 429, "Too many attempts", "Wait a while, up to an hour, then try again.")


@login_not_required
def server_error(request):
    # Deliberately plain: it must work even when the database or a template tag doesn't.
    from django.http import HttpResponseServerError
    from django.template.loader import render_to_string

    return HttpResponseServerError(render_to_string("errors/500.html"))
