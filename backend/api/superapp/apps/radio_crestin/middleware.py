"""
Subdomain routing middleware for asculta.radiocrestin.ro
"""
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
