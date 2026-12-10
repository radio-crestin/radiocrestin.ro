"""Sign-in mail (codes, confirmation and reset links) goes out private: the inbox never shows or keeps it.

On top of the component's adapter (closed sign-up, no staff status for self-registered users); superapp/settings.py
names it in ACCOUNT_ADAPTER."""
from superapp.apps.authentication.adapters import SuperAppAccountAdapter


class AccountAdapter(SuperAppAccountAdapter):
    def render_mail(self, template_prefix, email, context, headers=None):
        headers = {**(headers or {}), 'X-Email-Private': '1'}
        return super().render_mail(template_prefix, email, context, headers=headers)
