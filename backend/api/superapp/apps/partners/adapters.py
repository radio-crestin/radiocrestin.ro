"""allauth's adapter for this project (ACCOUNT_ADAPTER in superapp/settings.py): the authentication app's
(closed sign-up, lockout, directory checks), plus the partner portal's choices.

- After signing in, a partner goes to the portal (/parteneri/), staff to the admin as before.
- On the portal's pages, and for partners anywhere, the account emails (a new password, the password changed, no
  account with that address) are the portal's Romanian ones, and the new-password link opens the portal's page.
"""
from allauth.core import context as allauth_context
from django.urls import reverse

from superapp.apps.authentication.adapters import SuperAppAccountAdapter
from superapp.apps.radio_crestin.mail import capped_backend

PORTAL_PREFIX = '/parteneri/'
PORTAL_EMAILS = {
    'account/email/password_reset_key': 'partners/emails/password_reset_key',
    'account/email/password_reset': 'partners/emails/password_reset',
    'account/email/password_changed': 'partners/emails/password_changed',
    'account/email/unknown_account': 'partners/emails/unknown_account',
}


def user_display(user) -> str:
    """How allauth names a person (ACCOUNT_USER_DISPLAY): "Ana Admin", else the email. The user's own str() is
    "Admin Ana admin@example.com", the directory's order and the address, which "Signed in as ..." doesn't need."""
    return user.get_full_name() or user.email or str(user)


def is_partner(user) -> bool:
    from .access import is_partner as partner

    return partner(user)


def on_portal(request) -> bool:
    return request is not None and request.path.startswith(PORTAL_PREFIX)


class PartnerAccountAdapter(SuperAppAccountAdapter):
    def get_login_redirect_url(self, request):
        if is_partner(request.user):
            return reverse('partners:home')
        return super().get_login_redirect_url(request)

    def render_mail(self, template_prefix, email, context, headers=None):
        request = context.get('request') or allauth_context.request
        if template_prefix in PORTAL_EMAILS and (on_portal(request) or is_partner(context.get('user'))):
            template_prefix = PORTAL_EMAILS[template_prefix]
        # allauth's emails (sign-in, password reset, confirmation, security notices) are account mail: the daily
        # email limit keeps room for them past the notifications' own (radio_crestin/mail/capped_backend.py).
        headers = {**(headers or {}), capped_backend.ACCOUNT_HEADER: 'account'}
        return super().render_mail(template_prefix, email, context, headers=headers)

    def get_reset_password_from_key_url(self, key):
        if on_portal(self.request):
            from .services import accounts

            uidb36, _sep, token = key.partition('-')
            return accounts.portal_url(reverse('partners:password_reset_key', kwargs={'uidb36': uidb36, 'key': token}))
        return super().get_reset_password_from_key_url(key)
