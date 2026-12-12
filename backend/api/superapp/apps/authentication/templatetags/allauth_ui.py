import logging

from allauth.account.adapter import get_adapter
from allauth.core.exceptions import ImmediateHttpResponse
from django import template
from django.conf import settings
from slippers.templatetags.slippers import register_components

logger = logging.getLogger(__name__)

register = template.Library()


@register.simple_tag
def allauth_ui_theme():
    return settings.ALLAUTH_UI_THEME


@register.simple_tag(takes_context=True)
def signup_is_open(context):
    """Whether the account adapter accepts sign-ups, so templates can hide sign-up links when it doesn't."""
    request = context.get("request")
    if request is None:
        return False
    try:
        return bool(get_adapter(request).is_open_for_signup(request))
    except ImmediateHttpResponse:
        return False


@register.simple_tag(takes_context=True)
def page_messages(context):
    """The request's messages, for components (slippers renders them without the page's context)."""
    request = context.get("request")
    if request is None:
        return []
    from django.contrib.messages import get_messages

    return list(get_messages(request))


@register.filter
def second_factor_default(user):
    """The method the second step offers first: "totp" or "webauthn" (second_factor.default_kind)."""
    from ..second_factor import default_kind

    return default_kind(user) if user is not None and getattr(user, "pk", None) else ""


@register.simple_tag(takes_context=True)
def profile_back_url(context):
    """Personal details, for an account page's way back, when the person may open it (profile_links.py); else ""."""
    from ..profile_links import profile_url

    request = context.get("request")
    return profile_url(request) if request is not None else ""


@register.simple_tag(takes_context=True)
def unfold_site_context(context):
    """The admin site's unfold context (colours, border radius, styles, scripts, favicons) for the allauth pages.

    The allauth views are not admin views, so the layout asks the admin site for the same values unfold's own
    skeleton renders: the pages then follow the project's UNFOLD["COLORS"], ["STYLES"] and ["SITE_FAVICONS"].
    """
    request = context.get("request")
    if request is None:
        return {}
    try:
        from superapp.apps.admin_portal.sites import superapp_admin_site

        return superapp_admin_site.each_context(request)
    except Exception:
        logger.exception("allauth layout: could not read the admin site's unfold context")
        return {}


register_components(
    {
        "container": "components/container.html",
        "form": "components/form.html",
        "form_field": "components/form_field.html",
    },
    register,
)
