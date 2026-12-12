"""The page framework: custom admin pages in the theme's look, with the permission
declared on the page.

- `UIPage`: a page of the admin (a TemplateView). Set `title`, `permission` (see `allowed`), `template_name`
  (extends `ui/layouts/page.html`); optionally
  `summary` / `get_summary()` (one plain sentence on the state),
  `get_primary_action()` (the one filled button), `get_actions()`,
  `get_breadcrumbs()`, `live` (seconds: the content refreshes itself),
  `needs_charts`, `boost_safe`.
- `UIFormPage`: the same around a Django form (FormView): on success a
  message (a toast) and a redirect (htmx gets HX-Location / HX-Redirect).
- `UIModelPage`: an extra page of a model admin (its `custom_urls`, or an
  `actions_detail` with `url_path`): objects come from the admin's own
  queryset, so site scoping holds.
- `ui_page(view, path, name)`: the entry for `extend_superapp_admin_urlpatterns`
  (the admin's sign-in check, then the page's permission, before the view runs).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from django.contrib import messages
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Model
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.views.generic import FormView, TemplateView

from superapp.apps.admin_portal.ui.pages import PageHeader
from superapp.apps.admin_portal.ui.seen import lock_row, seen_form

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from django import forms
    from django.http import HttpRequest, HttpResponse
    from django.utils.functional import Promise

    from superapp.apps.admin_portal.ui.pages import Action, Crumb

    # None: any user the admin lets in; "app.codename": a Django permission; several: all of them;
    # a callable(request) -> bool for anything else.
    Permission = str | Sequence[str] | Callable[[HttpRequest], bool] | None


def allowed(request: HttpRequest, permission: Permission) -> bool:
    """Whether the request's user may open a page that needs ``permission``: an active staff user the admin lets
    in (``admin_site.has_permission``), holding the permission."""
    from superapp.apps.admin_portal.sites import superapp_admin_site  # noqa: PLC0415

    if not superapp_admin_site.has_permission(request):
        return False
    if permission is None:
        return True
    if callable(permission):
        return bool(permission(request))
    names = [permission] if isinstance(permission, str) else list(permission)
    return request.user.has_perms(names)


def check(request: HttpRequest, permission: Permission) -> None:
    """PermissionDenied unless ``allowed``."""
    if not allowed(request, permission):
        raise PermissionDenied


class UIPageMixin:
    """What every page of ours has: Unfold's context (sidebar, branding), the
    page header (`ui_page`), and the permission it needs."""

    title: ClassVar[str | Promise]
    # What the page needs (see `allowed`); None: any user the admin lets in.
    permission: ClassVar[Permission] = None
    summary: ClassVar[str | Promise | None] = None
    # Boosted navigation may swap this page in (it needs no load-time scripts).
    boost_safe: ClassVar[bool] = True
    # Load Chart.js (Unfold's charts) on this page.
    needs_charts: ClassVar[bool] = False
    # Load Apache ECharts (report pages: themes/base/js/components/chart.js).
    needs_echarts: ClassVar[bool] = False
    # Seconds: the page's content (`{% partialdef ui-content %}`) refreshes itself.
    live: ClassVar[int | None] = None
    # False: the page refreshes itself without the "Live" mark .
    live_mark: ClassVar[bool] = True

    request: HttpRequest

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        check(request, self.permission)  # the page's declared permission
        return super().dispatch(request, *args, **kwargs)  # type: ignore[misc, no-any-return]

    def get_summary(self) -> str | Promise | None:
        return self.summary

    def get_breadcrumbs(self) -> list[Crumb]:
        return []

    def get_primary_action(self) -> Action | None:
        return None

    def get_actions(self) -> list[Action]:
        return []

    def get_badges(self) -> list[tuple[str, str | Promise]]:
        """Pills next to the title: (tone, text)."""
        return []

    def get_title(self) -> str | Promise:
        return self.title

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        from superapp.apps.admin_portal.sites import superapp_admin_site  # noqa: PLC0415

        context: dict[str, Any] = super().get_context_data(**kwargs)  # type: ignore[misc]
        self.request.current_app = superapp_admin_site.name
        title = self.get_title()
        context.update(superapp_admin_site.each_context(self.request))
        context.update(
            title=title,
            ui_page=PageHeader(
                title=title,
                summary=self.get_summary(),
                crumbs=self.get_breadcrumbs(),
                primary=self.get_primary_action(),
                actions=self.get_actions(),
                live=self.live,
                live_mark=self.live_mark,
                badges=self.get_badges(),  # type: ignore[arg-type]
            ),
            ui_needs_charts=self.needs_charts,
            ui_needs_echarts=self.needs_echarts,
        )
        return context


class UIPage(UIPageMixin, TemplateView):
    """A page of our own."""


class UIFormPage(UIPageMixin, FormView):  # type: ignore[type-arg]
    """A page around one form: on success a toast and a redirect."""

    success_message: ClassVar[str | Promise] = ""
    # What posting the form needs, when more than seeing the page (see `allowed`).
    edit_permission: ClassVar[Permission | None] = None

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        _ensure_edit(request, self.edit_permission)
        return super().post(request, *args, **kwargs)

    def get_success_message(self, form: forms.Form) -> str | Promise:
        return self.success_message

    def form_valid(self, form: Any) -> HttpResponse:
        message = self.get_success_message(form)
        if message:
            messages.success(self.request, str(message))
        return HttpResponseRedirect(self.get_success_url())


class UIModelPage(UIPage):
    """An extra page of a model admin: `as_view(model_admin=admin)`, objects
    from `self.get_object()` (the admin's queryset: site scoping holds)."""

    model_admin: Any = None
    pk_url_kwarg: ClassVar[str] = "object_id"

    def get_object(self) -> Model:
        if self.model_admin is None:
            msg = f"{type(self).__name__}.as_view(model_admin=...) is required."
            raise ImproperlyConfigured(msg)
        queryset = self.model_admin.get_queryset(self.request)
        try:
            return get_object_or_404(queryset, pk=self.kwargs[self.pk_url_kwarg])  # type: ignore[no-any-return]
        except (ValueError, ValidationError) as exc:
            raise Http404 from exc  # not a key of this table

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["model_admin"] = self.model_admin
        context["opts"] = getattr(self.model_admin, "opts", None)
        return context


def _ensure_edit(request: HttpRequest, permission: Permission | None) -> None:
    """A page's write permission, for its POSTs (the page's own permission
    only lets people see it)."""

    if permission is not None:
        check(request, permission)


def ui_page(view: type[UIPageMixin], path: str, name: str, *, cacheable: bool = False) -> Any:
    """The URL pattern for extend_superapp_admin_urlpatterns: the admin's own sign-in check (a visitor who isn't
    signed in goes to the sign-in page, and back here afterwards), then the page's permission (dispatch).

    `cacheable=True` leaves out the admin's never_cache, for a view that sets its own caching: a fragment answering
    with an ETag and `Cache-Control: private, max-age=...` (django.views.decorators.http.condition,
    patch_cache_control). Only for responses that depend on nothing but the signed-in person and the URL."""
    from django.urls import path as url_path  # noqa: PLC0415

    from superapp.apps.admin_portal.sites import superapp_admin_site  # noqa: PLC0415

    return url_path(path, superapp_admin_site.admin_view(view.as_view(), cacheable=cacheable), name=name)  # type: ignore[attr-defined]


class UIEditCardsMixin:
    """Cards that edit in place on a UIPage: each
    card is one Django form.

        edit_cards = {"window": UpdateWindowForm, "notes": NotesForm}

        def get_card_form_kwargs(self, card):   # e.g. {"instance": self.policy}
        def save_card(self, card, form):        # default: form.save()
        def get_card_message(self, card, form): # the toast after a save

    The template draws each with ui/components/edit_card.html inside a
    partial named after the card's id (`card-<key>`), e.g.

        {% partialdef card-window inline %}
          {% component "ui/components/edit_card.html" with id="card-window" card="window"
             form=card_forms.window title=_("Update window") open=ui_open.window %}
          {% endcomponent %}
        {% endpartialdef %}

    A POST names its card (`_card`): valid, it is saved and the page answers
    with a redirect to itself (htmx loads only that card again, a toast says
    so); invalid, the page renders again with that card open and its errors
    (htmx swaps only that card). `save_card` may refuse with a
    `forms.ValidationError` (e.g. a name taken meanwhile): shown like an
    invalid form. A card of one record (a ModelForm with its `instance`)
    saves only what the person changed (utilities/seen.py); with the default
    `save_card` its row is locked from the Save's read to its write (a page's
    own `save_card` keeps its service's locks and their order)."""

    edit_cards: ClassVar[dict[str, type[forms.BaseForm]]] = {}
    # What saving a card needs, when more than seeing the page (see `allowed`):
    # checked before any card is saved.
    edit_permission: ClassVar[Permission | None] = None
    request: HttpRequest

    def get_card_form_kwargs(self, card: str) -> dict[str, Any]:
        return {}

    def get_card_form(self, card: str, data: Any = None, files: Any = None) -> forms.BaseForm:
        made = seen_form(self.edit_cards[card])  # a record's card: only what was changed (422)
        return made(data=data, files=files, **self.get_card_form_kwargs(card))

    def save_card(self, card: str, form: forms.BaseForm) -> None:
        save = getattr(form, "save", None)
        if callable(save):
            save()

    def get_card_message(self, card: str, form: forms.BaseForm) -> str | Promise:
        from django.utils.translation import gettext  # noqa: PLC0415

        return gettext("Saved.")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context: dict[str, Any] = super().get_context_data(**kwargs)  # type: ignore[misc]
        forms_by_card = {card: self.get_card_form(card) for card in self.edit_cards}
        forms_by_card.update(kwargs.get("card_forms", {}))
        context["card_forms"] = forms_by_card
        context.setdefault("ui_open", {})
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        from django.http import HttpResponseBadRequest  # noqa: PLC0415

        _ensure_edit(request, self.edit_permission)
        card = request.POST.get("_card", "")
        if card not in self.edit_cards:
            return HttpResponseBadRequest()
        with transaction.atomic():  # a record's card: its row locked from read to write
            record = self.get_card_form_kwargs(card).get("instance")
            # Only for the generic save: a page's own `save_card` (a service) keeps
            # that service's locks in its own order, advisory locks before rows
            # (ui/model_admin.py ThemeAdminMixin._saves_itself says why).
            generic = type(self).save_card is UIEditCardsMixin.save_card
            if generic and isinstance(record, Model) and record.pk is not None:
                lock_row(type(record), record.pk)
                record.refresh_from_db()  # what the card's form starts from: the row now
            form = self.get_card_form(card, data=request.POST, files=request.FILES)
            saved = False
            if form.is_valid():
                try:
                    self.save_card(card, form)
                except ValidationError as exc:  # refused while saving (a name taken meanwhile)
                    form.add_error(None, exc)
                else:
                    saved = True
        if saved:
            messages.success(request, str(self.get_card_message(card, form)))
            return HttpResponseRedirect(request.get_full_path())
        context = self.get_context_data(card_forms={card: form}, **kwargs)
        context["ui_open"] = {card: True}
        return self.render_to_response(context)  # type: ignore[attr-defined, no-any-return]
