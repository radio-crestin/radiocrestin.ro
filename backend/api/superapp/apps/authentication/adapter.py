"""Sign-in mail (codes, confirmation and reset links) goes out private: the inbox never shows or keeps it."""
from allauth.account.adapter import DefaultAccountAdapter


class AccountAdapter(DefaultAccountAdapter):
    def render_mail(self, template_prefix, email, context, headers=None):
        headers = {**(headers or {}), 'X-Email-Private': '1'}
        return super().render_mail(template_prefix, email, context, headers=headers)
