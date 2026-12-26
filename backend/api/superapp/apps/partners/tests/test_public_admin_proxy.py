"""The admin is public behind Cloudflare and Traefik: Django sees HTTPS and the visitor, never the proxy.

Sign-in limits (allauth), the partners' access-code limit and the audit trail all count per visitor; behind the
proxy every request's own address (REMOTE_ADDR) is Traefik's, so one visitor's failures would lock out everyone.
"""

import os
from unittest import skipIf

from allauth.account.adapter import get_adapter
from django.conf import settings
from django.test import RequestFactory, SimpleTestCase, override_settings

from superapp.apps.admin_portal.audit.services import client_address
from superapp.apps.partners.adapters import PartnerAccountAdapter

TRAEFIK = '10.42.3.17'
CLOUDFLARE_EDGE = '162.158.90.4'
VISITOR = '198.51.100.7'


def through_cloudflare(**headers):
    """A request as Traefik hands it on: Cloudflare appended the visitor, Traefik the Cloudflare edge."""
    return RequestFactory().get(
        '/accounts/login/', REMOTE_ADDR=TRAEFIK, HTTP_HOST='admin.radiocrestin.ro',
        HTTP_X_FORWARDED_FOR=f'1.2.3.4, {VISITOR}, {CLOUDFLARE_EDGE}', **headers,
    )


class VisitorAddressTests(SimpleTestCase):
    def test_allauth_uses_the_project_adapter(self):
        self.assertIsInstance(get_adapter(), PartnerAccountAdapter)

    def test_allauth_rate_limits_count_the_visitor_not_traefik(self):
        self.assertEqual(get_adapter().get_client_ip(through_cloudflare()), VISITOR)

    def test_a_direct_caller_is_its_own_address_whatever_it_forwards(self):
        request = RequestFactory().get('/', REMOTE_ADDR='203.0.113.9', HTTP_X_FORWARDED_FOR=VISITOR)
        self.assertEqual(get_adapter().get_client_ip(request), '203.0.113.9')

    def test_the_audit_trail_records_the_visitor(self):
        self.assertEqual(client_address(through_cloudflare()), VISITOR)

    def test_a_visitor_on_a_cloudflare_address_cannot_forge_one(self):
        # WARP's and Workers' addresses are Cloudflare's: the hop they send further left is not believed.
        warp = '104.28.12.34'
        request = RequestFactory().get('/accounts/login/', REMOTE_ADDR=TRAEFIK,
                                       HTTP_X_FORWARDED_FOR=f'203.0.113.66, {warp}, {CLOUDFLARE_EDGE}')
        self.assertEqual(get_adapter().get_client_ip(request), warp)
        self.assertEqual(client_address(request), warp)


@override_settings(ALLOWED_HOSTS=['admin.radiocrestin.ro'])
class HttpsBehindTheProxyTests(SimpleTestCase):
    def test_a_visitor_on_https_is_secure_and_links_say_https(self):
        request = through_cloudflare(HTTP_X_FORWARDED_PROTO='https')
        self.assertTrue(request.is_secure())
        self.assertEqual(request.build_absolute_uri('/portal/'), 'https://admin.radiocrestin.ro/portal/')

    def test_a_visitor_on_plain_http_is_not(self):
        self.assertFalse(through_cloudflare(HTTP_X_FORWARDED_PROTO='http').is_secure())

    @skipIf(os.environ.get('DEBUG') == 'true', "a laptop's settings (DEBUG) keep the cookies on plain http")
    def test_production_cookies_travel_over_https_only(self):
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        self.assertTrue(settings.CSRF_COOKIE_SECURE)
