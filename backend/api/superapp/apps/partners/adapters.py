"""allauth's adapter for this project (ACCOUNT_ADAPTER in superapp/settings.py): the authentication app's
(closed sign-up, lockout, directory checks), plus the partners' emails; every account email goes out private through
the email app (its codes and links never shown or kept in the inbox).

Partners sign in to the admin like staff (access.py). Their account emails (a new password, the password changed) are
the partners' plain Romanian ones (templates/partners/emails/), as every email they get.
"""

from superapp.apps.authentication.adapters import SuperAppAccountAdapter
from superapp.apps.email.backend import PRIVATE_HEADER
from superapp.apps.radio_crestin.mail import capped_backend
from superapp.apps.radio_crestin.utils.client_request import client_ip, safe_ip

PARTNER_EMAILS = {
    'account/email/password_reset_key': 'partners/emails/password_reset_key',
    'account/email/password_reset': 'partners/emails/password_reset',
    'account/email/password_changed': 'partners/emails/password_changed',
}


def user_display(user) -> str:
    """How allauth names a person (ACCOUNT_USER_DISPLAY): "Ana Admin", else the email. The user's own str() is
    "Admin Ana admin@example.com", the directory's order and the address, which "Signed in as ..." doesn't need."""
    return user.get_full_name() or user.email or str(user)


def is_partner(user) -> bool:
    from .access import is_partner as partner

    return partner(user)


class PartnerAccountAdapter(SuperAppAccountAdapter):
    def get_client_ip(self, request):
        """The visitor's address, not the proxy's: allauth's rate limits (sign-in, password reset, a second factor,
        passkeys) count per address, and behind Traefik every request's own address (REMOTE_ADDR) is Traefik's."""
        return safe_ip(client_ip(request)) or super().get_client_ip(request)

    def post_login(self, request, user, *, redirect_url=None, **kwargs):
        """A partner lands on Home after signing in (middleware.landing), whatever page sent it to the sign-in."""
        if is_partner(user):
            from allauth.account.utils import get_next_redirect_url

            from .middleware import landing

            redirect_url = landing(redirect_url or get_next_redirect_url(request))
        return super().post_login(request, user, redirect_url=redirect_url, **kwargs)

    def render_mail(self, template_prefix, email, context, headers=None):
        if template_prefix in PARTNER_EMAILS and is_partner(context.get('user')):
            template_prefix = PARTNER_EMAILS[template_prefix]
        # allauth's emails (sign-in, password reset, confirmation, security notices) are account mail: the daily
        # email limit keeps room for them past the notifications' own (radio_crestin/mail/capped_backend.py), and
        # they go out private: the inbox never shows or keeps their codes and links (email/backend.py).
        headers = {**(headers or {}), capped_backend.ACCOUNT_HEADER: 'account', PRIVATE_HEADER: '1'}
        return super().render_mail(template_prefix, email, context, headers=headers)
