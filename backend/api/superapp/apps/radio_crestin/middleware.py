"""
Subdomain routing middleware for asculta.radiocrestin.ro
"""
from django.conf import settings
from django.utils import translation
from django.utils.translation.trans_real import parse_accept_lang_header

from . import views


class SubdomainRoutingMiddleware:
    """
    Middleware to route asculta subdomain requests to ShareLinkRedirectView.
    Handles asculta.radiocrestin.ro/* and asculta.localhost/*
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
        self.view = views.ShareLinkRedirectView.as_view()
    
    def __call__(self, request):
        # Get the host without port
        host = request.get_host().lower().split(':')[0]
        
        # Check if this is the asculta subdomain
        if host.startswith('asculta.'):
            # Get the path (remove leading slash)
            station_path = request.path_info.lstrip('/')
            
            # Call ShareLinkRedirectView with station_path as kwarg
            return self.view(request, station_path=station_path)
        
        # Process normally for non-asculta subdomains
        return self.get_response(request)

class SignedInTimeZoneMiddleware:
    """admin_portal's TimeZoneMiddleware (the admin's time zone from Settings > General), for requests with a session.

    Reading the General settings costs a query per request, and it runs before the page cache: without this, every
    call of the apps, the website and the streaming pods (no session, no admin dates) would query the database, also
    when the answer comes from the cache. superapp/settings.py puts it in the component's place.
    """

    def __init__(self, get_response):
        from superapp.apps.admin_portal.settings_groups.general import TimeZoneMiddleware

        self.get_response = get_response
        self.with_time_zone = TimeZoneMiddleware(get_response)

    def __call__(self, request):
        from django.conf import settings

        if settings.SESSION_COOKIE_NAME not in request.COOKIES:
            return self.get_response(request)
        return self.with_time_zone(request)


class PublicApiLanguageMiddleware:
    """The public API answers in the language it did before the admin went Romanian (settings.py LANGUAGE_CODE): the
    one the client asks for, by the language cookie or Accept-Language, among English, Romanian and German, else
    English. Its answers are mostly codes and data, but Django's messages, help texts in GraphQL and the
    Content-Language header would otherwise turn Romanian for the apps and the website. Every other path keeps
    LocaleMiddleware's choice (Romanian). Right after LocaleMiddleware (superapp/settings.py)."""

    PATHS = ('/api/', '/graphql', '/v1/graphql', '/health/', '/ready/', '/radio-crestin/api/')
    LANGUAGES = ('en', 'ro', 'de')
    DEFAULT = 'en'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path_info.startswith(self.PATHS):
            return self.get_response(request)
        language = self.asked_language(request)
        translation.activate(language)
        request.LANGUAGE_CODE = language
        response = self.get_response(request)
        response.headers['Content-Language'] = language
        return response

    @classmethod
    def asked_language(cls, request):
        """Django's own choice (get_language_from_request) over this list: the cookie, then each Accept-Language entry
        in order of preference ("ro-RO" counts as "ro"), up to a "*"."""
        asked = [request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME) or '']
        for code, _quality in parse_accept_lang_header(request.headers.get('Accept-Language', '')):
            if code == '*':
                break
            asked.append(code)
        for code in asked:
            base = code.lower().split('-')[0]
            if base in cls.LANGUAGES:
                return base
        return cls.DEFAULT
