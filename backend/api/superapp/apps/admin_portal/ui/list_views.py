"""Saved views as tabs on the theme's list (ui/model_admin.py; DESIGN_SYSTEM.md §10 "Views").

A view is a set of the list's search and filters in the URL. Three kinds share the tab row, in this order:

- "All" and the admin's `ui_quick_filters` (QuickFilter: a condition in Python, `?view=<id>`);
- the admin's `ui_views = [("All", {}), (_("Succeeded"), {"status__exact": "succeeded"})]`: plain query parameters
  (`?status__exact=succeeded&view=succeeded`); a view with no parameters is the "All" tab; a third item
  `{"more": True}` keeps a view under "⋯", `{"key": "paid"}` names it in links (`?view=paid` alone expands to the
  view's parameters);
- the person's own views ("+ Save as": `SavedView`, `?<its query>&view=s<pk>`), which they rename, delete and drag
  into their order. A saved view started from a quick filter keeps it (`base`).

`view` names the tab; the parameters do the filtering, through the ChangeList as if typed (so nothing a saved view
holds bypasses lookup_allowed, the filters or the admin's queryset). The tab stays current while the person changes
the filters; then it is "dirty" and "+ Save as" offers to keep the result. No counts on tabs (no COUNT per tab);
`ui_view_counts = True` keeps the count cards (one conditional-aggregation query, ui/admin.py) for a review queue.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode

from django import forms
from django.http import HttpResponse, HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

if TYPE_CHECKING:
    from django.http import HttpRequest

VIEW_VAR = "view"
# The marker field of the views' POSTs to the list (save, rename, delete, order).
VIEW_FIELD = "_ui_view"
# Not part of a view's state: the page, the quick look, rows per page, sorting, the view itself, Django's error flag.
NOT_STATE = frozenset({"p", "look", "per", "o", "view", "e", "_changelist_filters", "_to_field", "_popup"})
MAX_VIEWS = 50
MAX_QUERY = 2000
SAVED = re.compile(r"^s(\d{1,12})$")


@dataclass
class Tab:
    key: str
    label: str
    href: str
    params: tuple[tuple[str, str], ...] = ()
    current: bool = False
    own: bool = False
    pk: int | None = None
    count: int | None = None
    more: bool = False
    base: str = ""

    def __getitem__(self, name: str) -> Any:
        # tab["label"]: what count cards used to be (dicts).
        return getattr(self, name)


def state(pairs: Any) -> tuple[tuple[str, str], ...]:
    """A query's search and filters, sorted (a QueryDict, a dict of lists, or (key, value) pairs)."""
    if hasattr(pairs, "lists"):
        items = [(k, v) for k, values in pairs.lists() for v in values]
    elif isinstance(pairs, dict):
        items = [(k, v) for k, values in pairs.items() for v in (values if isinstance(values, list) else [values])]
    else:
        items = list(pairs)
    return tuple(sorted((str(k), str(v)) for k, v in items if k not in NOT_STATE and not str(k).startswith("_ui") and v != ""))


def page_key(model_admin: Any) -> str:
    return str(model_admin.model._meta.label_lower)


@dataclass(frozen=True)
class AdminView:
    key: str
    label: str
    params: tuple[tuple[str, str], ...]
    more: bool = False


def admin_views(model_admin: Any) -> list[AdminView]:
    """The admin's `ui_views`: (label, params) or (label, params, options), options {"key": "...", "more": True}
    (a view kept under "⋯"). The key is the label's slug unless given ("" for the one without parameters: the "All"
    tab)."""
    found: list[AdminView] = []
    seen: set[str] = set()
    for entry in getattr(model_admin, "ui_views", None) or ():
        label, params = entry[0], entry[1]
        options = entry[2] if len(entry) > 2 else {}  # noqa: PLR2004
        options = {"key": options} if isinstance(options, str) else dict(options)
        own = state(params)
        key = "" if not own else (options.get("key") or slugify(str(label)) or f"v{len(found)}")
        if key in seen:
            key = f"{key}-{len(found)}"
        seen.add(key)
        found.append(AdminView(key, str(label), own, bool(options.get("more"))))
    return found


def saved_views(request: HttpRequest, model_admin: Any) -> list[Any]:
    """The person's own views of this list (one query, kept on the request)."""
    from superapp.apps.admin_portal.ui.models import SavedView  # noqa: PLC0415

    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return []
    memo: dict[str, list[Any]] = request.__dict__.setdefault("_ui_saved_views", {})
    key = page_key(model_admin)
    if key not in memo:
        memo[key] = list(SavedView.objects.filter(user_id=user.pk, page=key))
    return memo[key]


def saved_view(request: HttpRequest, model_admin: Any, key: str) -> Any:
    match = SAVED.match(key or "")
    if not match:
        return None
    return next((view for view in saved_views(request, model_admin) if view.pk == int(match.group(1))), None)


def href(params: tuple[tuple[str, str], ...], key: str) -> str:
    pairs = list(params) + ([(VIEW_VAR, key)] if key else [])
    return f"?{urlencode(pairs)}" if pairs else "?"


def expand(request: HttpRequest, model_admin: Any) -> str:
    """A link that names only a view (`?view=failed`, a saved `?view=s12`): the address with the view's parameters
    (sorting and rows per page kept), so the list shows what the tab does; "" when there is nothing to add."""
    key = str(request.GET.get(VIEW_VAR, "") or "")
    if not key or state(request.GET):
        return ""
    saved = saved_view(request, model_admin, key)
    if saved is not None:
        params = state(parse_qsl(saved.query))
    else:
        params = next((view.params for view in admin_views(model_admin) if view.key == key), ())
    if not params:
        return ""
    kept = [(name, request.GET[name]) for name in ("o", "per") if request.GET.get(name)]
    return request.path + href((*params, *kept), key)


class NameForm(forms.Form):
    name = forms.CharField(max_length=60, strip=True, error_messages={"required": gettext_lazy("Name your view.")})


def _back(request: HttpRequest, fallback: str) -> str:
    back = str(request.POST.get("next") or "")
    if back and url_has_allowed_host_and_scheme(back, {request.get_host()}, require_https=request.is_secure()):
        return back
    return fallback


def _answer(request: HttpRequest, url: str) -> HttpResponse:
    """Where the list goes next: with htmx, its results fetched into the page and the address pushed; else a
    redirect (303: the browser asks with GET)."""
    from superapp.apps.admin_portal.ui.htmx import is_htmx  # noqa: PLC0415

    if is_htmx(request):
        import json  # noqa: PLC0415

        return HttpResponse(status=200, headers={
            "HX-Location": json.dumps({"path": url, "target": "#ui-results", "swap": "outerHTML"}),
        })  # fmt: skip
    return HttpResponseRedirect(url, status=303)


def handle_post(request: HttpRequest, model_admin: Any) -> HttpResponse:
    """The views' POSTs to the list (VIEW_FIELD = save | rename | delete | order), for the person's own views of this
    list only; the list's view permission is needed."""
    from django.core.exceptions import PermissionDenied  # noqa: PLC0415
    from django.http import HttpResponseBadRequest  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.models import SavedView  # noqa: PLC0415

    if not request.user.is_authenticated or not model_admin.has_view_permission(request):
        raise PermissionDenied
    mine = SavedView.objects.filter(user=request.user, page=page_key(model_admin))
    op = request.POST.get(VIEW_FIELD)
    here = request.path
    if op == "save":
        form = NameForm(request.POST)
        params = state(request.GET)
        query = urlencode(params)
        if not form.is_valid() or not params or len(query) > MAX_QUERY or mine.count() >= MAX_VIEWS:
            return HttpResponseBadRequest(_("The view couldn't be saved."))
        quick = {f.id for f in getattr(model_admin, "ui_quick_filters", ()) or ()}
        base = str(request.GET.get(VIEW_VAR, "") or "")
        base = base if base in quick else ""
        last = mine.order_by("-position").values_list("position", flat=True).first()
        view = SavedView.objects.create(
            user=request.user, page=page_key(model_admin), name=form.cleaned_data["name"], query=query, base=base,
            position=(last or 0) + 1,
        )  # fmt: skip
        return _answer(request, here + href(params, f"s{view.pk}"))
    if op == "rename":
        form = NameForm(request.POST)
        view = mine.filter(pk=_int(request.POST.get("pk"))).first()
        if view is None or not form.is_valid():
            return HttpResponseBadRequest(_("The view couldn't be renamed."))
        view.name = form.cleaned_data["name"]
        view.save(update_fields=["name"])
        return _answer(request, _back(request, here))
    if op == "delete":
        view = mine.filter(pk=_int(request.POST.get("pk"))).first()
        back = _back(request, here)
        if view is not None:
            if f"{VIEW_VAR}=s{view.pk}" in back:
                back = here  # the view shown is gone: "All"
            view.delete()
        return _answer(request, back)
    if op == "order":
        wanted = [_int(pk) for pk in request.POST.getlist("pk")]
        known = {view.pk: view for view in mine}
        for position, pk in enumerate((pk for pk in wanted if pk in known), start=1):
            if known[pk].position != position:
                known[pk].position = position
                known[pk].save(update_fields=["position"])
        return HttpResponse(status=204)
    return HttpResponseBadRequest(_("Unknown request."))


def _int(value: Any) -> int | None:
    text = str(value or "")
    return int(text) if text.isdigit() and len(text) < 13 else None  # noqa: PLR2004
