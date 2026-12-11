"""The portal speaks Romanian: its pages, and the messages Django and allauth write on them (password rules,
sign-in errors), whatever the browser asks for. The admin keeps its language."""
from django.utils import translation

from .adapters import PORTAL_PREFIX

PORTAL_LANGUAGE = 'ro'


class PortalLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith(PORTAL_PREFIX):
            return self.get_response(request)
        translation.activate(PORTAL_LANGUAGE)
        request.LANGUAGE_CODE = PORTAL_LANGUAGE
        response = self.get_response(request)
        response.headers.setdefault('Content-Language', PORTAL_LANGUAGE)
        return response
