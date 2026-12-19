"""Ways between the account pages under /accounts/ and admin-portal's Settings › Personal details (profile_sections.py).

- ``profile_url(request, section)``: Personal details at a section, for a request whose account may open the admin and
  isn't held on the second-factor setup (second_factor.py); "" otherwise (no admin-portal with that page, a visitor, an
  account without admin access, a held sign-in: those keep the account pages).
- ``folded(view, section)``: an account page that Personal details now shows (the second-factor overview, the passkey
  list, the sessions, the connected accounts) sends such a request there on GET; its POSTs (sign out the other
  sessions, disconnect an account) work as before, and their answer comes back to the section the same way.
- ``device_of(user_agent)``: "Chrome on macOS", for the sessions table.
"""

from __future__ import annotations

import re
from functools import wraps

from django.http import HttpResponseRedirect
from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext as _

from .second_factor import SETUP_SESSION_KEY

# Checked in order: Edge and Opera say Chrome too, and Chrome says Safari.
BROWSERS = (("Edg", "Edge"), ("OPR", "Opera"), ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari"))
SYSTEMS = (("iPhone", "iOS"), ("iPad", "iPadOS"), ("Android", "Android"), ("Mac OS X", "macOS"),
           ("Windows", "Windows"), ("CrOS", "ChromeOS"), ("Linux", "Linux"))  # fmt: skip


def profile_url(request, section: str = "") -> str:
    session = getattr(request, "session", None)
    if session is None or session.get(SETUP_SESSION_KEY):
        return ""
    try:
        from superapp.apps.admin_portal.settings_groups.profile import section_url
        from superapp.apps.admin_portal.sites import superapp_admin_site
    except ImportError:
        return ""
    if not superapp_admin_site.has_permission(request):
        return ""
    try:
        return section_url(section) if section else reverse("admin:settings_profile")
    except NoReverseMatch:
        return ""


def folded(view, section: str):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        url = profile_url(request, section) if request.method == "GET" else ""
        return HttpResponseRedirect(url) if url else view(request, *args, **kwargs)

    return wrapper


def device_of(user_agent: str) -> str:
    agent = user_agent or ""
    browser = next((name for token, name in BROWSERS if re.search(rf"\b{token}/", agent)), "")
    system = next((name for token, name in SYSTEMS if token in agent), "")
    if browser and system:
        return _("%(browser)s on %(system)s") % {"browser": browser, "system": system}
    return browser or system or _("Unknown browser")
