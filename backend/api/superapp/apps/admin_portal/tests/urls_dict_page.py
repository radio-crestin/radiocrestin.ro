"""The project's URLs plus a throwaway admin site whose apps add one page as a ``{"path", "view", "name"}`` dict
(test_admin_pages). The project's are there for the sidebar, which links to its admin."""

from unittest import mock

from django.http import HttpResponse
from django.urls import path
from django.views import View
from superapp.urls import urlpatterns as project_urlpatterns

from .. import sites


class Hello(View):
    def get(self, request, context):
        return HttpResponse(f"Hello from {context['title']}")


def _an_apps_pages(patterns, apps):
    patterns.append({"path": "hello/", "view": Hello, "name": "hello"})


site = sites.SuperAppAdminSite(name="dict_pages")
with mock.patch.object(sites, "extend_superapp_admin_urlpatterns", _an_apps_pages):
    urlpatterns = [*project_urlpatterns, path("dict-pages/", site.urls)]
