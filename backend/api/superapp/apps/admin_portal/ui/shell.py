"""The shell's numbers and names (sidebar badges and counts, the deployment's
name): each is computed at most once per request and kept 30 seconds in the
shared cache (`SUPERAPP_UI_CACHE`, "default"; per user, or for everyone), and a page reads all of them in one
query (`get_many`), so the shell costs one small query per page, usually.
If the cache can't be reached (the cache service down), every value is
computed for the request instead: pages, sign-in among them, keep working.

**A held account** (`hold`, `held`): one that may open only its own account
pages for now (e.g. it still has to set up its second factor: an
authentication middleware decides and says so with `hold(request, True)`).
Those pages are drawn inside the shell, so for such an account the shell
draws nothing that comes from outside the page itself: no layer of an app,
no numbers, no search, nothing that asks for another page by itself. Whoever
draws such a thing asks `held(request)` first. An account is not held unless
an app said so for this request and this account."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, TypeVar

from django.core.cache import caches

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest

T = TypeVar("T")
SECONDS = 30
_HELD = "_ui_held"  # on the request: (the account's key, held or not), once somebody said


def _cache():  # noqa: ANN202
    """settings.SUPERAPP_UI_CACHE ("default" unless the project names another of its CACHES)."""
    from django.conf import settings  # noqa: PLC0415

    return caches[getattr(settings, "SUPERAPP_UI_CACHE", "default")]


# Every name this process has asked for (name -> kept per user), so the next
# request reads them all at once.
_KNOWN: dict[str, bool] = {}
_LOADED = "_ui_shell_loaded"
log = logging.getLogger(__name__)


def _account(request: HttpRequest) -> object:
    """The key of the request's account (None: nobody is signed in)."""
    return getattr(getattr(request, "user", None), "pk", None)


def hold(request: HttpRequest, is_held: bool) -> None:
    """Said by whoever decides it (the authentication middleware), once for
    a page request: this request's account is held, or it is not. Kept with
    the account it was said for."""
    request.__dict__[_HELD] = (_account(request), bool(is_held))


def held(request: HttpRequest | None) -> bool:
    """Whether the shell must draw nothing from outside the page for this
    request: an app (the authentication middleware) said this account is held,
    e.g. until it has set up its second factor. Not held unless somebody says
    so; no request at all is held (nothing to draw it for)."""
    if request is None:
        return True
    return request.__dict__.get(_HELD) == (_account(request), True)


def _unreachable(error: Exception) -> None:
    log.warning("The UI cache can't be reached (%s): computing the shell's values.", error)


def key(name: str, user_pk: object = None, *, per_user: bool = True) -> str:
    """The shared cache's key of one shell value."""
    return f"ui-shell:{name}:{user_pk if per_user else '-'}"


def cached(
    request: HttpRequest,
    name: str,
    compute: Callable[[], T],
    *,
    per_user: bool = True,
    valid: Callable[[T], bool] | None = None,
) -> T:
    """`valid`: whether a kept value still holds (else it is computed again),
    e.g. one made before a change it depends on (guided_setup/navigation.py)."""
    memo = _loaded(request, name, per_user=per_user)
    if name in memo and (valid is None or valid(memo[name])):  # type: ignore[arg-type]
        return memo[name]  # type: ignore[return-value]
    user_pk = getattr(request.user, "pk", None) if hasattr(request, "user") else None
    value = compute()
    kept = key(name, user_pk, per_user=per_user)
    try:
        # With its own key: a value read back under another key is no value.
        _cache().set(kept, (kept, value), SECONDS)
    except Exception as error:  # noqa: BLE001 - any cache failure: the value is computed anyway
        _unreachable(error)
    memo[name] = value
    return value


def peek(request: HttpRequest, name: str, *, per_user: bool = True) -> object | None:
    """A kept value as it is (None: none kept), read with the others in the
    same one query; never computed, never written."""
    return _loaded(request, name, per_user=per_user).get(name)


def _loaded(request: HttpRequest, name: str, *, per_user: bool) -> dict[str, object]:
    """This request's shell values: all of them read in one query, once."""
    memo: dict[str, object] = request.__dict__.setdefault("_ui_shell", {})
    _KNOWN.setdefault(name, per_user)
    if not request.__dict__.get(_LOADED):
        request.__dict__[_LOADED] = True
        user_pk = getattr(request.user, "pk", None) if hasattr(request, "user") else None
        # A copy: another thread of this worker may add a name meanwhile.
        keys = {key(n, user_pk, per_user=p): n for n, p in list(_KNOWN.items())}
        try:
            found_values = _cache().get_many(list(keys))
        except Exception as error:  # noqa: BLE001 - any cache failure: computed instead
            _unreachable(error)
            found_values = {}
        for found, value in found_values.items():
            if isinstance(value, tuple) and len(value) == 2 and value[0] == found:
                memo[keys[found]] = value[1]
    return memo


def forget(name: str) -> None:
    """A value kept for everyone changed (e.g. the deployment's name): every
    process reads it again on its next page (within SECONDS if the cache
    can't be reached now)."""
    try:
        _cache().delete(key(name, per_user=False))
    except Exception as error:  # noqa: BLE001 - the kept value expires by itself
        _unreachable(error)


_ROLE = "_ui_role_label"  # on the request: the account's role in the project's words, once read


def role_label(request: HttpRequest | None) -> str:
    """The signed-in account's role in the project's words, or "" for the theme's own ("Administrator", "Staff",
    and "Admin" under the site's name). `SUPERAPP_ROLE_LABEL`: a callable, or its dotted path, taking the request and
    giving a str or None; a project whose outside users are staff too (partners, clients) names them with it, as
    is_staff alone would call them "Staff". Read once per request (the account menu and the switcher both ask)."""
    from django.conf import settings  # noqa: PLC0415
    from django.utils.module_loading import import_string  # noqa: PLC0415

    hook = getattr(settings, "SUPERAPP_ROLE_LABEL", None)
    if not hook or request is None or not getattr(getattr(request, "user", None), "is_authenticated", False):
        return ""
    if not hasattr(request, _ROLE):
        found = (import_string(hook) if isinstance(hook, str) else hook)(request)
        setattr(request, _ROLE, str(found) if found else "")
    return str(getattr(request, _ROLE))
