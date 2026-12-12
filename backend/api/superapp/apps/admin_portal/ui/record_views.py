"""The record page's own views (ui/model_admin.py; UIDetailMixin.get_urls): notes, the metadata dialog, one
field in a dialog (`<id>/field/<name>/`, `field_edit`), a list row's "…" menu (`<id>/row-menu/`), and the two
answers a small dialog of an object action gives (`dialog_response`, `saved_response`).

An object action's own dialog is a view of the admin (its `get_urls`, before super()'s) that answers with
`dialog_response(request, context)` and, once its form is saved, `saved_response(model_admin, request, obj,
toast=...)`. The showcase's payment refund and cancel do it: example/superapp/apps/showcase/admin/payment.py.

Every view is the admin's (`admin_site.admin_view`: signed in, staff, CSRF), reads the record through the admin's
`get_object` (its queryset, so its scoping) and checks the admin's permissions on it. Changes are POSTs only.

- notes (`ui_notes = True`): `<id>/notes/` adds one, `<id>/notes/<note>/pin/` pins or unpins it,
  `<id>/notes/<note>/delete/` deletes it. Writing needs the right to change the record; deleting is its author's (or
  `admin_portal.delete_note`'s). With htmx the answer is "Recent activity" again, with the rail's pinned note out of
  band; without, back to the record page.
- metadata: `<id>/metadata/` shows the keys and values in a dialog and saves them through the admin's own
  `save_model` and `log_change` (the audit trail and history see it as any edit); the answer is 204 with `HX-Trigger:
  ui:saved` (the dialog closes, the page re-renders its content), or back to the record page without JavaScript.
- an ordered related list (`ui_related` with `order_field` / `remove`, ui/related_lists.py):
  `<id>/related/<accessor>/order/` saves its new order, `<id>/related/<accessor>/remove/` asks "Remove 2 stations?"
  and deletes the ticked rows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django import forms
from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from superapp.apps.admin_portal.ui import containers, timeline
from superapp.apps.admin_portal.ui.htmx import is_htmx
from superapp.apps.admin_portal.ui.record_actions import admin_url

if TYPE_CHECKING:
    from django.http import HttpRequest

# Entries "Recent activity" and "Events" show before "View all".
SHOWN = 10
METADATA_MAX_PAIRS = 50
METADATA_KEY_MAX = 40
METADATA_VALUE_MAX = 500
# The rows "Remove 12 stations?" names before "and 4 more".
REMOVE_NAMES_SHOWN = 8


def post_only(view: Any) -> Any:
    """A view of the admin's (model_admin, request, ...) that only takes a POST (405 for anything else)."""
    from functools import wraps  # noqa: PLC0415

    @wraps(view)
    def wrapped(model_admin: Any, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        return view(model_admin, request, *args, **kwargs)  # type: ignore[no-any-return]

    return wrapped


def record_or_404(model_admin: Any, request: HttpRequest, object_id: str) -> Any:
    obj = model_admin.get_object(request, unquote(object_id))
    if obj is None or not model_admin.has_view_permission(request, obj):
        raise Http404
    return obj


def row_menu(model_admin: Any, request: HttpRequest, object_id: str) -> HttpResponse:
    """A list row's "…" menu, asked for when it opens (js/components/row_menu.js): the record's object actions, or
    the list's own menu, built as when the list drew every menu (ui/table.py row_menus: each action's own
    permission), for whoever may see the record in the admin's queryset (else 404)."""
    from types import SimpleNamespace  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.table import row_menus  # noqa: PLC0415

    obj = record_or_404(model_admin, request, object_id)
    found = row_menus(SimpleNamespace(model_admin=model_admin, opts=model_admin.opts), request, obj)
    title = _("Actions for %(name)s") % {"name": obj}
    context = {"actions": found.get("actions"), "items": found.get("menu"), "title": title}
    return TemplateResponse(request, "ui/list/row_menu.html", context)


def back_to(model_admin: Any, obj: Any, anchor: str = "") -> HttpResponseRedirect:
    return HttpResponseRedirect(admin_url(model_admin, "change", obj.pk) + (f"#{anchor}" if anchor else ""))


def saved_response(model_admin: Any, request: HttpRequest, obj: Any, toast: str = "") -> HttpResponse:
    """A dialog's form saved: containers.saved() (the container closes and the page re-renders its content), or back
    to the record page without JavaScript. `toast` ("Payment refunded", under 30 characters) is shown only when the
    dialog was opened away from the record's page (from a list row), where the result can't be seen: then the answer
    is 200 with the toast out of band and nothing else swapped."""
    from django.contrib.messages import SUCCESS  # noqa: PLC0415
    from django.contrib.messages.storage.base import Message  # noqa: PLC0415
    from django.template.loader import render_to_string  # noqa: PLC0415

    if not (containers.container_of(request) or is_htmx(request)):
        return back_to(model_admin, obj)
    closed = containers.saved()
    if toast and not _on_record_page(model_admin, request, obj):
        html = render_to_string("ui/shell/toasts_oob.html", {"messages": [Message(SUCCESS, toast)]}, request=request)
        return HttpResponse(html, headers={"HX-Trigger": closed["HX-Trigger"], "HX-Reswap": "none"})
    return closed


def _on_record_page(model_admin: Any, request: HttpRequest, obj: Any) -> bool:
    from urllib.parse import urlsplit  # noqa: PLC0415

    current = request.headers.get("HX-Current-URL")
    return not current or urlsplit(current).path == admin_url(model_admin, "change", obj.pk)


def dialog_response(request: HttpRequest, context: dict[str, Any]) -> TemplateResponse:
    """A small dialog's form (ui/record/dialog.html, in ui/containers/frame.html): only its body inside a container
    (`X-UI-Container`) or an htmx request, else a page of the admin with it; a POST that comes back has errors
    (containers.invalid: 422). Context: title, form, url (where it posts), submit (the primary's words), notice (what
    it will do), danger, cancel (the record page), template (the form's own rows), size ("sm" by default). The
    form's widget media come with it (containers.widget_media), loaded before the dialog shows."""
    form = context.get("form")
    formset = context.get("formset")
    context = {
        "size": "sm",
        "media": containers.widget_media(form, [formset] if formset is not None else []),
        **context,
        "errors": [
            *context.get("errors", ()),
            *(form.non_field_errors() if form is not None and hasattr(form, "non_field_errors") else ()),
            *(formset.non_form_errors() if formset is not None else ()),
        ],
        "errors_shown": request.method == "POST",
    }
    container = bool(containers.container_of(request)) or is_htmx(request)
    page = "ui/record/dialog.html" if container else "ui/record/dialog_page.html"
    response = TemplateResponse(request, page, context)
    return containers.invalid(response) if request.method == "POST" else response


# --- Notes ------------------------------------------------------------------------------------------------------------


class NoteForm(forms.Form):
    body = forms.CharField(label=gettext_lazy("Note"), max_length=5000, strip=True)


def can_note(model_admin: Any, request: HttpRequest, obj: Any) -> bool:
    return bool(getattr(model_admin, "ui_notes", False)) and model_admin.has_change_permission(request, obj)


def can_delete_note(request: HttpRequest, note: Any) -> bool:
    return note.author_id == request.user.pk or request.user.has_perm("admin_portal.delete_note")


def activity_context(model_admin: Any, request: HttpRequest, obj: Any) -> dict[str, Any]:
    """What "Recent activity", "Events" and the rail's pinned note show."""
    entries = list(model_admin.get_ui_timeline(request, obj))
    events_apart = getattr(model_admin, "ui_events", True)
    shown = timeline.activity(entries) if events_apart else entries  # no "Events": its edits join the timeline
    notes_on = bool(getattr(model_admin, "ui_notes", False))
    writer = can_note(model_admin, request, obj)
    pinned = next((e.note for e in entries if e.note is not None and e.note.pinned), None)
    return {
        "ui_activity_title": getattr(model_admin, "ui_activity_title", None) or _("Recent activity"),
        "ui_activity": shown[:SHOWN],
        "ui_activity_more": len(shown) > SHOWN,
        "ui_edits": timeline.edits(entries)[:SHOWN],
        "ui_events_on": events_apart,
        # In the right column (ui/admin.py UIDetailMixin), unless the admin keeps it in the main one.
        "ui_activity_aside": getattr(model_admin, "ui_activity_aside", True)
        and not getattr(model_admin, "ui_activity_first", False),
        "ui_history_url": admin_url(model_admin, "history", obj.pk),
        "ui_notes_on": notes_on,
        "ui_note_url": admin_url(model_admin, "note_add", obj.pk) if writer else "",
        "ui_note_writer": writer,
        "ui_pinned_note": pinned if notes_on else None,
        "ui_note_admin": model_admin,
        "ui_record": obj,
    }


def _activity_response(model_admin: Any, request: HttpRequest, obj: Any, **extra: Any) -> HttpResponse:
    if not is_htmx(request):
        return back_to(model_admin, obj, "ui-activity")
    context = {**activity_context(model_admin, request, obj), "ui_oob": True, **extra}
    return TemplateResponse(request, "ui/record/activity_response.html", context)


@post_only
def note_add(model_admin: Any, request: HttpRequest, object_id: str) -> HttpResponse:
    from superapp.apps.admin_portal.ui.notes import Note  # noqa: PLC0415

    obj = record_or_404(model_admin, request, object_id)
    if not can_note(model_admin, request, obj):
        raise PermissionDenied
    form = NoteForm(request.POST)
    if not form.is_valid():
        return _activity_response(model_admin, request, obj, ui_note_form=form)
    Note.objects.create(record=obj, author=request.user, body=form.cleaned_data["body"])
    return _activity_response(model_admin, request, obj)


@post_only
def note_pin(model_admin: Any, request: HttpRequest, object_id: str, note_id: int) -> HttpResponse:
    from superapp.apps.admin_portal.ui.notes import Note  # noqa: PLC0415

    obj = record_or_404(model_admin, request, object_id)
    if not can_note(model_admin, request, obj):
        raise PermissionDenied
    note = get_object_or_404(Note.objects.on(obj), pk=note_id)
    note.pinned = not note.pinned
    note.save(update_fields=["pinned"])
    return _activity_response(model_admin, request, obj)


def note_delete(model_admin: Any, request: HttpRequest, object_id: str, note_id: int) -> HttpResponse:
    """"Delete this note?" in a small dialog; its POST deletes it (its author, or `admin_portal.delete_note`)."""
    from superapp.apps.admin_portal.ui.notes import Note  # noqa: PLC0415

    obj = record_or_404(model_admin, request, object_id)
    note = get_object_or_404(Note.objects.on(obj), pk=note_id)
    if not getattr(model_admin, "ui_notes", False) or not can_delete_note(request, note):
        raise PermissionDenied
    if request.method == "POST":
        note.delete()
        return saved_response(model_admin, request, obj)
    context = {
        **model_admin.admin_site.each_context(request),
        "title": _("Delete this note?"),
        "notice": _("It goes from the record's activity for everyone. This can't be undone."),
        "quote": note.html,
        "url": admin_url(model_admin, "note_delete", obj.pk, note.pk),
        "cancel": admin_url(model_admin, "change", obj.pk),
        "submit": _("Delete note"),
        "danger": True,
        "size": "sm",
        "opts": model_admin.model._meta,
        "original": obj,
    }
    return dialog_response(request, context)


# --- Metadata ---------------------------------------------------------------------------------------------------------


class PairForm(forms.Form):
    key = forms.CharField(label=gettext_lazy("Key"), max_length=METADATA_KEY_MAX, required=False, strip=True)
    value = forms.CharField(
        label=gettext_lazy("Value"),
        max_length=METADATA_VALUE_MAX,
        required=False,
        strip=True,
        widget=forms.Textarea(attrs={"rows": 1}),
    )

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        if data.get("value") and not data.get("key"):
            self.add_error("key", _("Give this value a key."))
        return data


class BasePairFormSet(forms.BaseFormSet):
    def clean(self) -> None:
        keys = [form.cleaned_data.get("key") for form in self.forms if form.cleaned_data.get("key")]
        if len(keys) != len(set(keys)):
            raise forms.ValidationError(_("Each key can be used once."))

    def pairs(self) -> dict[str, str]:
        return {form.cleaned_data["key"]: form.cleaned_data.get("value", "") for form in self.forms
                if form.cleaned_data.get("key")}  # fmt: skip


PairFormSet = forms.formset_factory(
    PairForm, formset=BasePairFormSet, extra=0, max_num=METADATA_MAX_PAIRS, validate_max=True, absolute_max=100
)


def metadata(model_admin: Any, request: HttpRequest, object_id: str) -> HttpResponse:
    """The keys-and-values dialog of the admin's `ui_metadata_field`: only when the page shows that field to this
    person, it isn't read-only for them and they may change the record (else 404 for a GET, 403 for a POST). Saved
    through the admin's own form for that one field (`get_form(request, obj, fields=[name])`: its widgets and
    validation), `save_model` and `log_change`."""
    import json  # noqa: PLC0415

    from django.db import transaction  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.record import metadata_editable, metadata_field  # noqa: PLC0415

    obj = record_or_404(model_admin, request, object_id)
    name = metadata_field(model_admin, request, obj)
    if not metadata_editable(model_admin, request, obj, name):
        if request.method == "POST":
            raise PermissionDenied
        raise Http404
    current = getattr(obj, name, None)
    current = current if isinstance(current, dict) else {}
    initial = [{"key": key, "value": value if isinstance(value, str) else json.dumps(value)} for key, value in current.items()]
    formset = PairFormSet(request.POST or None, initial=initial or [{}], prefix="meta")
    errors: list[str] = []
    if request.method == "POST" and formset.is_valid():
        with transaction.atomic():
            obj = record_or_404(model_admin, request, object_id)  # locked for the save (ThemeAdminMixin.get_object)
            if not metadata_editable(model_admin, request, obj, name):  # the locked record decides, not the first read
                raise PermissionDenied
            form_class = model_admin.get_form(request, obj, change=True, fields=[name])
            form = form_class(data={name: json.dumps(formset.pairs(), ensure_ascii=False)}, instance=obj)
            if form.is_valid():
                saved = form.save(commit=False)
                model_admin.save_model(request, saved, form, change=True)
                if form.changed_data:
                    model_admin.log_change(request, saved, model_admin.construct_change_message(request, form, None))
                return saved_response(model_admin, request, saved)
        errors = [str(error) for error in form.errors.get(name, form.non_field_errors())]
    context = {
        **model_admin.admin_site.each_context(request),
        "title": _("Edit metadata"),
        "url": admin_url(model_admin, "metadata", obj.pk),
        "cancel": admin_url(model_admin, "change", obj.pk),
        "submit": _("Save"),
        "formset": formset,
        "errors": errors,
        "template": "ui/record/metadata_form.html",
        "opts": model_admin.model._meta,
        "original": obj,
    }
    return dialog_response(request, context)


def field_edit(model_admin: Any, request: HttpRequest, object_id: str, field_name: str) -> HttpResponse:
    """One field of the record in a small dialog ("Edit ✎" after a value in the rail: the description): only for a
    field the admin's fieldsets show this person, not read-only for them, on a record they may change (else 404 for
    a GET, 403 for a POST), checked again on the locked record right before the save. Through the admin's own form
    for that field (its widget and validation), `save_model` and `log_change`, the row locked for the save."""
    from django.db import transaction  # noqa: PLC0415

    from superapp.apps.admin_portal.ui.record import field_editable  # noqa: PLC0415

    name = field_name
    obj = record_or_404(model_admin, request, object_id)
    if not field_editable(model_admin, request, obj, name):
        if request.method == "POST":
            raise PermissionDenied
        raise Http404
    if getattr(model_admin, "ui_edit_in_page", False) and containers.container_of(request) and request.method == "GET":
        return containers.go(request.get_full_path())  # the admin edits as pages (ui/containers.py)
    form = model_admin.get_form(request, obj, change=True, fields=[name])(instance=obj)
    if request.method == "POST":
        with transaction.atomic():
            obj = record_or_404(model_admin, request, object_id)  # locked for the save (ThemeAdminMixin.get_object)
            if not field_editable(model_admin, request, obj, name):  # the locked record decides, not the first read
                raise PermissionDenied
            form_class = model_admin.get_form(request, obj, change=True, fields=[name])
            form = form_class(request.POST, request.FILES, instance=obj)
            if form.is_valid():
                saved = form.save(commit=False)
                model_admin.save_model(request, saved, form, change=True)
                if form.changed_data:
                    model_admin.log_change(request, saved, model_admin.construct_change_message(request, form, None))
                return saved_response(model_admin, request, saved)
    label = str(form.fields[name].label or name)
    context = {
        **model_admin.admin_site.each_context(request),
        "title": _("Edit %(field)s") % {"field": label[:1].lower() + label[1:]},
        "url": admin_url(model_admin, "field", obj.pk, name),
        "cancel": admin_url(model_admin, "change", obj.pk),
        "submit": _("Update"),
        "form": form,
        "opts": model_admin.model._meta,
        "original": obj,
    }
    return dialog_response(request, context)


# --- An ordered related list: its order, removing rows (ui/related_lists.py) -----------------------------------------


@post_only
def related_order(model_admin: Any, request: HttpRequest, object_id: str, accessor: str) -> HttpResponse:
    """An ordered list's new order (`ui_related` with `order_field`): its rows' keys from top to bottom, for whoever
    may change the related records; numbered again in one transaction, the record's rows locked. A key that isn't one
    of this record's rows the person sees (another record's row, one gone meanwhile): 400, nothing saved. The
    record's history and audit trail say which rows moved; the answer is containers.saved() (the page re-renders)."""
    from django.db import transaction  # noqa: PLC0415
    from django.http import HttpResponseBadRequest  # noqa: PLC0415

    from superapp.apps.admin_portal.ui import related_lists  # noqa: PLC0415

    parent = record_or_404(model_admin, request, object_id)
    entry, related_admin = related_lists.resolve(model_admin, request, accessor)
    if not entry.order_field:
        raise Http404
    if not related_admin.has_change_permission(request):
        raise PermissionDenied
    with transaction.atomic():
        locked = related_lists.lock(entry, parent)
        keys = related_lists.shown_keys(related_admin, request, entry, parent)
        form = related_lists.OrderForm(request.POST, keys=keys)
        if not form.is_valid():
            return HttpResponseBadRequest(" ".join(form.errors["order"]), content_type="text/plain; charset=utf-8")
        moved = related_lists.reorder(related_admin, request, entry, parent, locked, form.cleaned_data["order"])
        if moved:
            model_admin.log_change(request, parent, related_lists.moved_message(entry, moved))
    return saved_response(model_admin, request, parent)


def related_remove(model_admin: Any, request: HttpRequest, object_id: str, accessor: str) -> HttpResponse:
    """"Remove 2 stations?" for the ticked rows of a related list with `remove` (`?rows=<key>&rows=<key>`): their
    names, what stays, Cancel focused; its POST deletes them through the related admin, as its "Delete selected" does.
    Only this record's rows its queryset shows (else 400), for whoever may delete them (else 404 for a GET, 403 for a
    POST); when other records stop it, the dialog says so instead of offering the button."""
    from django.db import transaction  # noqa: PLC0415
    from django.http import HttpResponseBadRequest  # noqa: PLC0415
    from django.utils.translation import ngettext  # noqa: PLC0415

    from superapp.apps.admin_portal.ui import related_lists  # noqa: PLC0415
    from superapp.apps.admin_portal.ui.record import related_row_names  # noqa: PLC0415

    parent = record_or_404(model_admin, request, object_id)
    entry, related_admin = related_lists.resolve(model_admin, request, accessor)
    if not entry.removable or not related_admin.has_delete_permission(request):
        if request.method == "POST":
            raise PermissionDenied
        raise Http404
    shown = related_lists.rows(related_admin, request, entry, parent)
    form = related_lists.RemoveForm(request.POST if request.method == "POST" else request.GET, queryset=shown)
    if not form.is_valid():
        return HttpResponseBadRequest(" ".join(form.errors.get("rows", [])), content_type="text/plain; charset=utf-8")
    chosen = list(form.cleaned_data["rows"])
    if any(not related_admin.has_delete_permission(request, row) for row in chosen):
        raise PermissionDenied
    errors = related_lists.blockers(related_admin, request, chosen)
    if request.method == "POST" and not errors:
        with transaction.atomic():
            related_lists.remove(related_admin, request, entry, parent, chosen)
        return saved_response(model_admin, request, parent)
    count, names = len(chosen), related_row_names(related_admin, request, entry, chosen)
    things = entry.things(count)
    far = entry.far
    if far is not None:
        notice = _("This takes them out of this %(record)s; the %(things)s themselves stay.") % {
            "record": model_admin.model._meta.verbose_name, "things": entry.things(2)}  # fmt: skip
    else:
        notice = _("This deletes them. It can't be undone.")
    title = _("Remove %(name)s?") % {"name": names[0]} if count == 1 else _("Remove %(count)d %(things)s?") % {
        "count": count, "things": things}  # fmt: skip
    context = {
        **model_admin.admin_site.each_context(request),
        "title": title,
        "notice": notice,
        "names": names[:REMOVE_NAMES_SHOWN],
        "more": ngettext("and %(count)d more", "and %(count)d more", count - REMOVE_NAMES_SHOWN)
        % {"count": count - REMOVE_NAMES_SHOWN} if count > REMOVE_NAMES_SHOWN else "",
        "chosen": [row.pk for row in chosen],
        "url": admin_url(model_admin, "related_remove", parent.pk, accessor),
        "cancel": admin_url(model_admin, "change", parent.pk),
        "submit": _("Remove %(thing)s") % {"thing": things} if count == 1 else _("Remove %(count)d %(things)s") % {
            "count": count, "things": things},  # fmt: skip
        "errors": errors,
        "danger": True,
        "template": "ui/record/related_remove.html",
        "opts": model_admin.model._meta,
        "original": parent,
    }
    if containers.container_of(request) or is_htmx(request):
        response = TemplateResponse(request, "ui/record/related_remove_dialog.html", context)
        return containers.invalid(response) if request.method == "POST" else response
    return dialog_response(request, context)
