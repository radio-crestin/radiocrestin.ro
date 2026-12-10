"""A URLconf that wires the admin portal's error handlers as a project would, for test_errors and
test_body_limit."""

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.http import Http404, HttpResponse
from django.urls import path
from django.views.decorators.csrf import csrf_exempt

from superapp.urls import urlpatterns as project_urlpatterns

handler400 = "superapp.apps.admin_portal.errors.bad_request"
handler403 = "superapp.apps.admin_portal.errors.permission_denied"
handler404 = "superapp.apps.admin_portal.errors.page_not_found"
handler500 = "superapp.apps.admin_portal.errors.server_error"

SECRET = "do-not-leak-7f3a"
SPOOLED: list = []


def forbidden(request):
    raise PermissionDenied(SECRET)


def missing(request):
    raise Http404(SECRET)


def broken(request):
    raise RuntimeError(SECRET)


def suspicious(request):
    raise SuspiciousOperation(SECRET)


def form(request):
    """CSRF-protected (not exempt)."""
    return HttpResponse("sent")


@csrf_exempt
def echo(request):
    """How much of the body arrived, and the uploaded files' sizes."""
    for upload in request.FILES.values():
        SPOOLED.append(upload.file)
    sizes = ",".join(str(upload.size) for upload in request.FILES.values())
    return HttpResponse(f"{len(request.POST)} fields, files {sizes}")


urlpatterns = [
    path("errors-test/forbidden/", forbidden),
    path("errors-test/missing/", missing),
    path("errors-test/broken/", broken),
    path("errors-test/suspicious/", suspicious),
    path("errors-test/form/", form),
    path("errors-test/echo/", echo),
    path("errors-test/upload/echo/", echo),
    *project_urlpatterns,
]
