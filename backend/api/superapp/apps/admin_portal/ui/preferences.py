"""The account menu's theme and language (ui/shell/account.html) as the person's own preferences: saved server side
(admin_portal.UserPreference), so they follow the person to every browser.

    prefs_of(request)    the stored theme (Unfold's value), table density, motion, page width and shortcuts; {} for
                         nobody
    theme_of(request)    the stored theme, for the page before its first paint (skeleton.html data-ui-theme, boot.js)
    stored(user)         every stored value as saved (theme, density, motion, page width, language, shortcuts; "" =
                         not chosen)
    save(user, **values) change some of them; Settings > Appearance saves theme, density, motion, page width and
                         language
    save_view            POST theme=light|dark|system, language=<code> and/or shortcuts=on|off: the account menu's
                         buttons and the keyboard shortcuts drawer's switch (`admin:ui_preferences`,
                         <admin>/ui/preferences/, signed in); a value it doesn't know is a 400 and nothing is saved
    languages_to_choose() whether there is a language to choose (more than one in LANGUAGES): with one, the account
                         menu, Settings > Appearance and Unfold's switch (UNFOLD["SHOW_LANGUAGES"]) show none

A language saved here is the person's language: LanguagePreferenceMiddleware activates it on every request (after
Django's LocaleMiddleware, which it overrides only for a signed-in person who chose one). admin_portal's settings put
it after LocaleMiddleware and AuthenticationMiddleware (settings.py insert_language_middleware; not without
LocaleMiddleware). A project that sets MIDDLEWARE after the apps' settings ran lists it there itself; `manage.py
check` warns when it is missing (admin_portal.W104) or before either of them (W105).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.utils import translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest

def languages_to_choose(request: HttpRequest | None = None) -> bool:
    """Whether people have a language to choose: the project offers more than one (settings.LANGUAGES). `request` is
    unused: Unfold calls its SHOW_LANGUAGES setting with it."""
    return len(settings.LANGUAGES) > 1


# Our preference -> Unfold's adminTheme value.
THEMES = {"light": "light", "dark": "dark", "system": "auto"}
FIELDS = ("theme", "density", "motion", "page_width", "language", "shortcuts")
SESSION_KEY = "admin_portal_language"  # kept in sessions: fixed


def _model() -> Any:
    """admin_portal.UserPreference, None while the project hasn't got it (an older migration state)."""
    try:
        return apps.get_model("admin_portal", "UserPreference")
    except LookupError:
        return None


def prefs_of(request: HttpRequest) -> dict[str, str]:
    """The signed-in person's stored theme (Unfold's value), density, motion, page width and shortcuts ("on" or
    "off"); {} for nobody. Read once per request."""
    user = getattr(request, "user", None)
    model = _model()
    if user is None or not user.is_authenticated or model is None:
        return {}
    memo: dict[str, str] = request.__dict__.setdefault("_ui_prefs", {})
    if not memo:
        fields = ("theme", "density", "motion", "page_width", "shortcuts")
        stored = model.objects.filter(user=user).values_list(*fields).first()
        theme, density, motion, page_width, shortcuts = stored or ("",) * len(fields)
        memo.update(
            theme=THEMES.get(theme or "", ""), density=density or "", motion=motion or "",
            page_width=page_width or "", shortcuts=shortcuts or "on", loaded="1",
        )  # fmt: skip
    return memo


def theme_of(request: HttpRequest) -> str:
    return prefs_of(request).get("theme", "")


def stored(user: Any) -> dict[str, str]:
    """The person's stored preferences as saved ("" for one not chosen; all "" without a row)."""
    model = _model()
    found = model.objects.filter(user=user).values(*FIELDS).first() if model is not None else None
    return {name: (found or {}).get(name) or "" for name in FIELDS}


def save(user: Any, *, request: HttpRequest | None = None, **values: str) -> Any:
    """Change some preferences (a value full_clean refuses raises ValidationError). The person's row is made (when
    missing) and locked on every save, even when nothing changes: two first saves at once (two quick clicks in the
    account menu) then come one after the other instead of both inserting it."""
    if unknown := sorted(set(values) - set(FIELDS)):
        msg = f"No preference called {unknown[0]!r}."
        raise ValueError(msg)
    model = _model()
    with transaction.atomic():
        preference, _made = model.objects.select_for_update().get_or_create(user=user)
        changed = [name for name, value in values.items() if getattr(preference, name) != value]
        for name in changed:
            setattr(preference, name, values[name])
        preference.full_clean(exclude=["user"])
        if changed:
            preference.save()
    if request is not None and "language" in changed and hasattr(request, "session"):
        request.session[SESSION_KEY] = preference.language
    return preference


def own_language(request: HttpRequest) -> str:
    """A signed-in person's own language (kept in the session, read from the preferences once per session); ""
    for none."""
    user = getattr(request, "user", None)
    model = _model()
    if user is None or not user.is_authenticated or model is None or not hasattr(request, "session"):
        return ""
    language = request.session.get(SESSION_KEY)
    if language is None:
        language = model.objects.filter(user=user).values_list("language", flat=True).first() or ""
        request.session[SESSION_KEY] = language
    return language if language in dict(settings.LANGUAGES) else ""


class LanguagePreferenceMiddleware:
    """A signed-in person's saved language wins over the browser's (after LocaleMiddleware)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        language = own_language(request)
        if language and language != translation.get_language():
            translation.activate(language)
            request.LANGUAGE_CODE = translation.get_language()
        return self.get_response(request)


@require_POST
def save_view(request: HttpRequest) -> HttpResponse:
    """POST theme=light|dark|system, language=<code> and/or shortcuts=on|off; then back where it was (an htmx
    request gets 204: the page already shows the change)."""
    values = {name: request.POST[name] for name in ("theme", "language", "shortcuts") if name in request.POST}
    try:
        save(request.user, request=request, **values)
    except (ValueError, ValidationError):  # a value it doesn't know: nothing saved
        return HttpResponse(status=400)
    if getattr(getattr(request, "htmx", None), "request", False):
        return HttpResponse(status=204)
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
        target = reverse("admin:index")
    response = HttpResponseRedirect(target)
    if "language" in values:
        response.set_cookie(
            settings.LANGUAGE_COOKIE_NAME,
            values["language"],
            secure=request.is_secure(),
            httponly=True,
            samesite="Lax",
            path="/",
        )
    return response
