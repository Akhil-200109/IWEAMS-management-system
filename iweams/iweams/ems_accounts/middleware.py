from django.conf import settings
from django.http import HttpResponse


class PrivatePagesMiddleware:
    """Stops browsers keeping signed-in pages, so Back shows nothing after logging out."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not response.has_header("Cache-Control"):
            response["Cache-Control"] = "private, no-store"
        response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(), payment=()")
        return response


class LargeRequestMiddleware:
    """Refuses oversized uploads before reading them, so they can't fill the disk."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        length = request.META.get("CONTENT_LENGTH") or "0"
        if not length.isdigit() or int(length) > settings.MAX_REQUEST_BYTES:
            return HttpResponse("This upload is too large. Go back and choose files smaller than 5 MB.", status=413, content_type="text/plain")
        return self.get_response(request)
