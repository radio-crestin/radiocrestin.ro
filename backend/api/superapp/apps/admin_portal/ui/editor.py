"""The document editor (themes/dashboard/DESIGN_SYSTEM.md §8 Editor): records that are
documents with an output (an invoice: its PDF, its email) are created and edited on a full-page focus editor with a
live preview, then reviewed in a dialog before they go out. Opt in per ModelAdmin with `ui_editor = "document"`; the
showcase's invoices use every part (example/superapp/apps/showcase/admin/invoice.py):

    class InvoiceAdmin(SuperAppModelAdmin):
        ui_editor = "document"
        ui_editor_key_field = "customer"
        ui_editor_autosave = True
        inlines = [InvoiceLineInline]           # ui_line_fields = ("description", "quantity", "unit_amount")

        def get_preview_tabs(self, request, obj):
            return [PreviewTab("pdf", _("PDF"), "shop/invoice/preview_pdf.html")]

        def get_review_options(self, request, obj):
            return [ReviewOption("finalize", _("Finalise only"), _("Finalise")),
                    ReviewOption("send", _("Finalise and send"), _("Finalise and send"))]

        def review_document(self, request, obj, mode, data):
            invoices.finalize(obj.pk, send=mode == "send", request=request)

The editor is the admin's own add and change view (`changeform_view`) drawn by another template, so validation,
permissions, `save_model` / `save_related`, the change log, the audit trail and `ui_seen` work as on every page:

- `add/` and `<pk>/edit/` (`<app>_<model>_editor`): a 68 px top bar (✕ | "Create invoice" … the autosave status,
  "Hide preview", the primary "Review invoice"), the form (the editor's fieldsets as sections, centred, at most
  608 px) and the preview pane (`get_preview_tabs`: one server template per tab, drawn in an iframe from what the
  form holds, again ~500 ms after each committed change; nothing is saved). A preview template extends
  `ui/editor/document.html` and draws with the `el-doc-*` classes. The record page (`<pk>/change/`) stays the
  record's page.
- Fields after `ui_editor_key_field` wait (inert, dimmed) until it has a value. With `ui_editor_autosave` the first
  valid key field creates the record (a draft), the address becomes its editor's, and every committed change saves
  it ("Draft saved at 14:20"); ✕ goes to the record's page without asking. Without autosave the form is guarded
  (js/components/dirty_form.js): leaving with changes asks first.
- Line items: an inline with `ui_line_fields = (title, quantity, price)` is edited as summary rows ("Design
  retainer × 1 …… €1,200.00 ✎"), a "Find or add an item" search (`get_editor_catalogue`) and a sub-form that opens in
  place with live maths while the other sections fade behind it. Under the hood it stays Django's inline formset.
- Review (`<pk>/review/`, `<app>_<model>_review`): a 944 px dialog, the choices on the left as a segmented control
  (`get_review_options`; the primary's words follow the choice), the preview on the right; `review_document` does the
  work, then the record's page. Opened directly it is a page. It starts on the first option, or on `?mode=<value>`
  (a draft's "Send invoice"): list the one that sends after one that doesn't, so sending is never the default.
- Duplicate (`<pk>/duplicate/`, `<app>_<model>_duplicate`, POST, with `ui_duplicate`): `duplicate_object`, then the
  copy's editor (or its page).

Options and hooks:

    ui_editor               "document": add and edit on the editor
    ui_editor_key_field     the field everything else waits for (e.g. "customer")
    ui_editor_autosave      True: the key field creates a draft and every change saves it
    ui_editor_fieldsets     the editor's sections (default: the admin's fieldsets without the ui-aside ones); a
                            fieldset with the class "ui-lines" and no fields is where the line items go
    ui_editor_add_title     "Create invoice" (default "Create <name>"); ui_editor_change_title ("Edit <name>")
    ui_editor_submit_label  the primary's words (default "Review <name>", or "Save <name>" without a review)
    ui_editor_currency_field  the field whose currency the line items' live maths use ("currency")
    ui_editor_edit_label    the record's "Edit <name>" action, which opens the editor while it may ("Edit draft")
    ui_editor_template      the editor's page ("ui/editor/editor.html")
    ui_review_form          the review dialog's Form (a "mode" choice field and the options' own fields)
    ui_duplicate            offer "Duplicate <name>" (POST <pk>/duplicate/)
    get_preview_tabs(request, obj)              [PreviewTab(slug, label, template)]
    get_preview_context(request, obj, lines)    more context for the preview templates
    get_editor_catalogue(request, query)        [CatalogueItem(label, hint, values)]: "Find or add an item"
    get_editor_disabled_reason(request, obj)    why this record can't be edited on the editor now (None: it can)
    format_line_amount(request, obj, quantity, price)   a line's amount as text ("€1,200.00")
    get_review_options(request, obj)            [ReviewOption(value, label, primary, description, fields)]
    get_review_title(request, obj)              "Review €1,500.00 invoice for Orbit Labs"
    review_document(request, obj, mode, data)   do it (finalise, send), in one transaction on the record locked and
                                                read again; a ValidationError is shown in the dialog
    duplicate_object(request, obj)              the copy (default: what the person's add form and line items set,
                                                no files)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any, ClassVar

from django.contrib.admin.utils import flatten_fieldsets, unquote
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.http import HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import NoReverseMatch, path, reverse
from django.utils import formats, timezone
from django.utils.text import capfirst
from django.utils.translation import gettext as _

from .containers import EDIT_VAR, FIELDSET_VAR, container_of, go, invalid
from .htmx import is_htmx
from .seen import lock_row

if TYPE_CHECKING:
    from collections.abc import Sequence

    from django import forms
    from django.db.models import Model
    from django.http import HttpRequest
    from django.utils.functional import Promise

    type Text = str | Promise

# What an editor request asks for (posted): save a draft, re-draw the line items, save then review, save.
EDITOR_VAR = "_ui_editor"
AUTOSAVE, LINES, REVIEW, SAVE = "autosave", "lines", "review", "save"
# The line a commit came from (its form's index): the line items come back with it open when it has errors.
LINE_VAR = "_ui_line"
# The editor's own requests (its script): answered in JSON.
EDITOR_HEADER = "X-UI-Editor"
# The fieldset class that marks where the line items go.
LINES_CLASS = "ui-lines"
# Catalogue matches "Find or add an item" lists.
CATALOGUE_LIMIT = 8


@dataclass(frozen=True)
class PreviewTab:
    """One tab of the preview: its slug (in the URL), its label and the template that draws the document."""

    slug: str
    label: Text
    template: str


@dataclass(frozen=True)
class CatalogueItem:
    """A catalogue match in "Find or add an item": its label, a hint ("€1,200.00") and the line's starting values."""

    label: Text
    hint: Text = ""
    values: dict[str, Any] = field(default_factory=dict)

    @property
    def values_json(self) -> str:
        return json.dumps({str(k): str(v) for k, v in self.values.items()})


@dataclass(frozen=True)
class ReviewOption:
    """One side of the review's segmented choice ("Finalise only"): the primary's words when it is chosen, one line
    describing it and the review form's fields that belong to it."""

    value: str
    label: Text
    primary: Text
    description: Text = ""
    fields: Sequence[str] = ()


def is_editor(request: HttpRequest) -> bool:
    return bool(getattr(request, "_ui_editor", False))


def wants_json(request: HttpRequest) -> bool:
    return request.headers.get(EDITOR_HEADER) == "1"


def _number(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value).replace(",", ".")) if value not in (None, "") else None
    except (InvalidOperation, ValueError):
        return None


class UIEditorMixin:
    """The document editor on a ModelAdmin (see the module's docstring); off unless `ui_editor = "document"`."""

    ui_editor: ClassVar[str | None] = None
    ui_editor_key_field: ClassVar[str | None] = None
    ui_editor_autosave: ClassVar[bool] = False
    ui_editor_fieldsets: ClassVar[Any] = None
    ui_editor_add_title: ClassVar[Text | None] = None
    ui_editor_change_title: ClassVar[Text | None] = None
    ui_editor_submit_label: ClassVar[Text | None] = None
    ui_editor_edit_label: ClassVar[Text | None] = None
    ui_editor_currency_field: ClassVar[str] = "currency"
    ui_editor_template: ClassVar[str] = "ui/editor/editor.html"
    ui_review_form: ClassVar[type[forms.BaseForm] | None] = None
    ui_duplicate: ClassVar[bool] = False

    model: type[Model]
    opts: Any
    admin_site: Any

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.ui_editor:
            # "Create invoice" opens the editor (a page), not the add dialog.
            self.ui_add_dialog = False

    # ------------------------------------------------------------------------------------------------ hooks
    def get_preview_tabs(self, request: HttpRequest, obj: Any) -> list[PreviewTab]:
        return []

    def get_preview_context(self, request: HttpRequest, obj: Any, lines: list[Any]) -> dict[str, Any]:
        return {}

    def get_editor_catalogue(self, request: HttpRequest, query: str) -> list[CatalogueItem]:
        return []

    def get_editor_disabled_reason(self, request: HttpRequest, obj: Any) -> str | None:
        return None

    def format_line_amount(self, request: HttpRequest, obj: Any, quantity: Decimal, price: Decimal) -> str:
        return formats.number_format(quantity * price, 2, force_grouping=True)

    def get_review_options(self, request: HttpRequest, obj: Any) -> list[ReviewOption]:
        return []

    def get_review_title(self, request: HttpRequest, obj: Any) -> str:
        return _("Review %(name)s") % {"name": obj}

    def review_document(self, request: HttpRequest, obj: Any, mode: str, data: dict[str, Any]) -> None:
        msg = f"{type(self).__name__}.review_document() is required with get_review_options()."
        raise NotImplementedError(msg)

    def duplicate_object(self, request: HttpRequest, obj: Any) -> Any:
        """A copy of the record as this person's add page would make it (as Django's "Save as new"), saved: the
        fields their add form sets (never read-only or excluded ones: those take their defaults), then the line items
        of each inline they may add to, with that inline form's fields. Override to set state of your own (a status,
        an owner). Files stay with the original: a stored name in two rows would be deleted (django-cleanup) as soon
        as either row's file changes, while the other still names it."""
        copy = _copy_of(obj, self.get_form(request, None, change=False).base_fields)  # type: ignore[attr-defined]
        copy.save()
        for inline in self._ui_line_inlines(request, obj):
            if not inline.has_add_permission(request, None):
                continue
            formset = inline.get_formset(request, None)
            for row in self._inline_rows(request, inline, obj):
                line = _copy_of(row, formset.form.base_fields)
                setattr(line, formset.fk.name, copy)
                line.save()
        return copy

    # ------------------------------------------------------------------------------------------------ actions
    def get_object_actions(self, request: HttpRequest, obj: Any) -> list[Any]:
        """The record's actions (ui/record_actions.py) with the editor's changes: "Edit <name>" opens the editor
        (a page) while the record may be edited there, else the drawer's form as before; "Duplicate <name>" shows
        "Duplicating…" while it works."""
        from dataclasses import replace  # noqa: PLC0415

        parent = getattr(super(), "get_object_actions", None)
        actions = list(parent(request, obj)) if parent is not None else []
        if not (self.ui_editor or self.ui_duplicate):
            return actions
        editor = ""
        if self.ui_editor and self.get_editor_disabled_reason(request, obj) is None:
            editor = self.editor_url(obj)
        duplicate = self.ui_editor_url("duplicate", obj.pk) if self.ui_duplicate else ""
        found = []
        for action in actions:
            if editor and action.container == "drawer" and "_edit=1" in action.url:
                action = replace(action, label=self.ui_editor_edit_label or action.label, url=editor, container="page")  # noqa: PLW2901
            elif duplicate and action.url == duplicate:
                action = replace(action, attrs={**action.attrs, "data-ui-pending": _("Duplicating…")})  # noqa: PLW2901
            found.append(action)
        return found

    # ------------------------------------------------------------------------------------------------ URLs
    def get_urls(self) -> list[Any]:
        urls: list[Any] = super().get_urls()  # type: ignore[misc]
        if not self.ui_editor and not self.ui_duplicate:
            return urls
        from functools import update_wrapper  # noqa: PLC0415

        def wrap(view: Any) -> Any:
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                return self.admin_site.admin_view(view)(*args, **kwargs)

            wrapper.model_admin = self  # type: ignore[attr-defined]
            return update_wrapper(wrapper, view)

        info = f"{self.opts.app_label}_{self.opts.model_name}"
        own = []
        if self.ui_editor:
            own += [
                path("<path:object_id>/edit/", wrap(self.editor_view), name=f"{info}_editor"),
                path("<path:object_id>/preview/<slug:tab>/", wrap(self.preview_view), name=f"{info}_preview"),
                path("preview/<slug:tab>/", wrap(self.preview_view), name=f"{info}_preview_add"),
                path("catalogue/", wrap(self.catalogue_view), name=f"{info}_catalogue"),
                path("<path:object_id>/review/", wrap(self.review_view), name=f"{info}_review"),
            ]
        if self.ui_duplicate:
            own.append(path("<path:object_id>/duplicate/", wrap(self.duplicate_view), name=f"{info}_duplicate"))
        # Before the admin's own: its catch-all <path:object_id>/ would take them.
        return own + urls

    def ui_editor_url(self, name: str, *args: Any) -> str:
        try:
            return reverse(f"{self.admin_site.name}:{self.opts.app_label}_{self.opts.model_name}_{name}", args=args)
        except NoReverseMatch:
            return ""

    def editor_url(self, obj: Any) -> str:
        """The record's editor ("" when the admin has none)."""
        return self.ui_editor_url("editor", obj.pk) if self.ui_editor else ""

    # ------------------------------------------------------------------------------------------------ the editor
    def changeform_view(
        self, request: HttpRequest, object_id: str | None = None, form_url: str = "", extra_context: Any = None
    ) -> HttpResponse:
        """The add page of a document admin is the editor (its change page stays the record's page)."""
        if self.ui_editor and object_id is None:
            request._ui_editor = True  # type: ignore[attr-defined]
            if request.method == "POST" and request.POST.get(EDITOR_VAR) == LINES:
                if not self.has_add_permission(request):  # type: ignore[attr-defined]
                    raise PermissionDenied
                return self._editor_lines(request, None)
        return super().changeform_view(request, object_id, form_url, extra_context)  # type: ignore[misc, no-any-return]

    def change_view(
        self, request: HttpRequest, object_id: str, form_url: str = "", extra_context: Any = None
    ) -> HttpResponse:
        """"Edit <name>" (`?_edit=1`) and a section's edit (`?_fieldset=`), from any link that asks for the record's
        form, are the editor while the record may be edited there: a draft is edited in one place."""
        if self.ui_editor and request.method == "GET" and (EDIT_VAR in request.GET or FIELDSET_VAR in request.GET):
            obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
            allowed = obj is not None and self.has_change_permission(request, obj)  # type: ignore[attr-defined]
            if allowed and self.get_editor_disabled_reason(request, obj) is None:
                url = self.editor_url(obj)
                return go(url) if container_of(request) else HttpResponseRedirect(url)
        return super().change_view(request, object_id, form_url, extra_context)  # type: ignore[misc, no-any-return]

    def editor_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """A record on the editor: whoever may change it, while `get_editor_disabled_reason` has nothing against it
        (else its page, saying why)."""
        from django.contrib import messages  # noqa: PLC0415

        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
        # Permission first (of no record: may they change any?): a hidden record answers as a missing one would.
        if not self.has_change_permission(request, obj):  # type: ignore[attr-defined]
            raise PermissionDenied
        if obj is None:
            return self._get_obj_does_not_exist_redirect(request, self.opts, object_id)  # type: ignore[attr-defined, no-any-return]
        reason = self.get_editor_disabled_reason(request, obj)
        if reason:
            if wants_json(request):
                return JsonResponse({"ok": False, "error": str(reason)}, status=409)
            messages.info(request, str(reason))
            return HttpResponseRedirect(self.ui_editor_url("change", obj.pk))
        request._ui_editor = True  # type: ignore[attr-defined]
        if request.method == "POST" and request.POST.get(EDITOR_VAR) == LINES:
            return self._editor_lines(request, obj)
        try:
            return self.changeform_view(request, object_id)  # type: ignore[attr-defined, no-any-return]
        except _Refused as refused:  # it changed since the page was loaded (see get_object): nothing was saved
            if wants_json(request):
                return JsonResponse({"ok": False, "error": refused.reason}, status=409)
            messages.info(request, refused.reason)
            return HttpResponseRedirect(self.ui_editor_url("change", obj.pk))

    def get_object(self, request: HttpRequest, object_id: str, from_field: Any = None) -> Any:
        """An editor's save (inside the change form's transaction) locks the record, however the request names it,
        and asks again whether the editor may change it: the first read decided the page, the locked record decides
        the save (a draft finalised meanwhile isn't written)."""
        saving = request.method == "POST" and is_editor(request)
        if saving:
            lock_row(self.model, object_id, from_field)  # type: ignore[attr-defined]
        obj = super().get_object(request, object_id, from_field)  # type: ignore[misc]
        if saving and obj is not None:
            reason = self.get_editor_disabled_reason(request, obj)
            if reason:
                raise _Refused(str(reason))
        return obj

    def get_form(self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any) -> Any:
        """On the editor a related field is its picker alone (no add / change links beside it), and one the address
        fills in (`add/?customer=12`, from the customer's page) starts chosen but stays a choice: the editor's saves
        post the whole form."""
        form = super().get_form(request, obj, change=change, **kwargs)  # type: ignore[misc]
        if is_editor(request):
            from django.contrib.admin.widgets import RelatedFieldWidgetWrapper  # noqa: PLC0415

            locked = getattr(self, "_ui_locked", None)  # ui/containers.py: what the drawer's add form locks
            prefilled = set(locked(request)) if locked is not None and obj is None else set()
            for name, field in form.base_fields.items():
                if isinstance(field.widget, RelatedFieldWidgetWrapper):
                    field.widget = field.widget.widget
                if name in prefilled:
                    field.disabled = False
        return form

    def get_fieldsets(self, request: HttpRequest, obj: Any = None) -> Any:
        if is_editor(request):
            return self.get_editor_fieldsets(request, obj)
        return super().get_fieldsets(request, obj)  # type: ignore[misc]

    def get_editor_fieldsets(self, request: HttpRequest, obj: Any) -> Any:
        if self.ui_editor_fieldsets:
            return self.ui_editor_fieldsets
        found = super().get_fieldsets(request, obj)  # type: ignore[misc]
        return [(name, opts) for name, opts in found if "ui-aside" not in (opts.get("classes") or ())]

    def get_inline_instances(self, request: HttpRequest, obj: Any = None) -> list[Any]:
        """On the editor only the line items' inline: the others stay on the record's page."""
        found: list[Any] = super().get_inline_instances(request, obj)  # type: ignore[misc]
        if is_editor(request):
            return [inline for inline in found if getattr(inline, "ui_line_fields", None)]
        return found

    def _ui_line_inlines(self, request: HttpRequest, obj: Any) -> list[Any]:
        found: list[Any] = super().get_inline_instances(request, obj)  # type: ignore[misc]
        return [inline for inline in found if getattr(inline, "ui_line_fields", None)]

    def render_change_form(
        self, request: HttpRequest, context: dict[str, Any], add: bool = False, change: bool = False,
        form_url: str = "", obj: Any = None,
    ) -> HttpResponse:  # fmt: skip
        if not is_editor(request):
            return super().render_change_form(request, context, add, change, form_url, obj)  # type: ignore[misc, no-any-return]
        from django.contrib.admin import ModelAdmin  # noqa: PLC0415

        # Django's own context (permissions, opts, media); the record page's and the add dialog's are not needed.
        response: TemplateResponse = ModelAdmin.render_change_form(
            self, request, context, add=add, change=change, form_url=form_url, obj=obj,  # type: ignore[arg-type]
        )  # fmt: skip
        response.context_data = {**(response.context_data or {}), **self._editor_context(request, context, obj)}
        if request.method == "POST" and wants_json(request):
            # A save that came back with errors: the form again, with them.
            html = render_to_string("ui/editor/form.html", response.context_data, request=request)
            return JsonResponse({"ok": False, "form": html}, status=400)
        response.template_name = self.ui_editor_template
        return response

    def _editor_context(self, request: HttpRequest, context: dict[str, Any], obj: Any) -> dict[str, Any]:
        from . import crumbs  # noqa: PLC0415

        adminform = context["adminform"]
        name = self.opts.verbose_name
        lines = self._editor_lines_context(request, obj, [f.formset for f in context.get("inline_admin_formsets", [])])
        key = self.ui_editor_key_field
        form = adminform.form
        keyed = obj is not None or not key or key not in form.fields or bool(form[key].value())
        sections = self._editor_sections(adminform, key, lines)
        editable = [form.fields[n] for n in form.fields if not form[n].is_hidden]
        required_mark = any(f.required for f in editable) and any(not f.required for f in editable)
        reviews = self.get_review_options(request, obj)
        submit = self.ui_editor_submit_label or (
            _("Review %(name)s") % {"name": name} if reviews else _("Save %(name)s") % {"name": name}
        )
        return {
            "ui_editor": {
                "title": self._editor_title(obj),
                "add_title": self.ui_editor_add_title or capfirst(_("Create %(name)s") % {"name": name}),
                "change_title": self.ui_editor_change_title or capfirst(_("Edit %(name)s") % {"name": name}),
                "action": self.editor_url(obj) if obj is not None else self.ui_editor_url("add"),
                "close": self.ui_editor_url("change", obj.pk) if obj is not None else self.ui_editor_url("changelist"),
                # The top bar's trail before the title ("Invoices › ACME-0042 › Edit invoice").
                "crumbs": crumbs.within(self, request, obj) if obj is not None else crumbs.trail(self, request),
                "autosave": bool(self.ui_editor_autosave),
                "key_field": key or "",
                "keyed": keyed,
                "sections": sections,
                "required_mark": required_mark,
                "currency_field": self.ui_editor_currency_field if self.ui_editor_currency_field in form.fields else "",
                "lines": lines,
                "tabs": self.get_preview_tabs(request, obj),
                "preview_url": (
                    self.ui_editor_url("preview", obj.pk, "tab").removesuffix("tab/")
                    if obj is not None else self.ui_editor_url("preview_add", "tab").removesuffix("tab/")
                ),
                "catalogue_url": self.ui_editor_url("catalogue"),
                "submit": capfirst(str(submit)),
                "saved_at": self._saved_at(obj) if obj is not None and self.ui_editor_autosave else "",
                "errors": context.get("errors"),
            },
        }

    def _editor_sections(self, adminform: Any, key: str | None, lines: list[Any]) -> list[dict[str, Any]]:
        """The editor's sections: one per fieldset (its title, description, whether it holds the line items) in
        order; the ones after the key field's wait for it (`after_key`). Line items without a "ui-lines" fieldset
        come last, under the inline's name."""
        sections: list[dict[str, Any]] = []
        seen_key = False
        for fieldset in adminform:
            names = flatten_fieldsets([(None, {"fields": fieldset.fields})])
            holds_key = bool(key and key in names)
            sections.append({
                "fieldset": fieldset,
                "title": fieldset.name,
                "description": fieldset.description,
                "lines": LINES_CLASS in (fieldset.classes or ""),
                "after_key": bool(key) and seen_key and not holds_key,
            })  # fmt: skip
            seen_key = seen_key or holds_key
        if lines and not any(section["lines"] for section in sections):
            sections.append({"fieldset": None, "title": lines[0]["plural"], "description": "", "lines": True,
                             "after_key": bool(key)})  # fmt: skip
        return sections

    def _editor_title(self, obj: Any) -> str:
        name = self.opts.verbose_name
        if obj is None:
            return str(self.ui_editor_add_title or capfirst(_("Create %(name)s") % {"name": name}))
        return str(self.ui_editor_change_title or capfirst(_("Edit %(name)s") % {"name": name}))

    def _saved_at(self, obj: Any) -> str:
        return _("Draft saved at %(time)s") % {"time": formats.time_format(timezone.localtime(), "TIME_FORMAT")}

    # ------------------------------------------------------------------------------------------------ line items
    def _editor_lines_context(self, request: HttpRequest, obj: Any, formsets: list[Any]) -> list[dict[str, Any]]:
        """Each line inline's formset with what its rows show (title, quantity, amount), their fields for the
        sub-form, the empty row for a new line, and the row that opens (one with errors)."""
        found = []
        inlines = self._ui_line_inlines(request, obj)
        for formset in formsets:
            inline = next((i for i in inlines if i.model is formset.model), None)
            if inline is None:
                continue
            names = tuple(inline.ui_line_fields)
            rows = [self._line_row(request, obj, formset, form, index, names) for index, form in enumerate(formset.forms)]
            open_row = next((row for row in rows if row["errors"]), None)
            found.append({
                "formset": formset,
                "rows": rows,
                "empty": self._line_row(request, obj, formset, formset.empty_form, "__prefix__", names),
                "open": str(open_row["index"]) if open_row else "",
                "name": capfirst(str(inline.verbose_name)),
                "plural": capfirst(str(inline.verbose_name_plural)),
                "title_field": names[0],
                "can_delete": bool(formset.can_delete),
                "can_add": formset.total_form_count() < formset.max_num,
            })  # fmt: skip
        return found

    def _line_row(  # noqa: PLR0913 - one row of one formset
        self, request: HttpRequest, obj: Any, formset: Any, form: Any, index: Any, names: tuple[str, ...]
    ) -> dict[str, Any]:
        title, quantity, price = names
        qty, unit = _number(form[quantity].value()), _number(form[price].value())
        deleting = bool(formset.can_delete and form.is_bound and form["DELETE"].value())
        own = {*names, "DELETE"}
        return {
            "form": form,
            "index": index,
            "title": form[title].value() or "",
            "quantity": form[quantity].value() or "",
            "amount": self.format_line_amount(request, obj, qty, unit) if qty is not None and unit is not None else "",
            "deleted": deleting and not form.errors,
            "saved": not form.instance._state.adding,  # a pk may be 0, or set before the row is saved (a UUID)
            "errors": bool(form.errors) and not deleting,
            "title_field": form[title],
            "quantity_field": form[quantity],
            "price_field": form[price],
            "others": [form[n] for n in form.fields if n not in own and not form[n].is_hidden],
            "hidden": [form[n] for n in form.fields if n not in own and form[n].is_hidden],
            "delete": form["DELETE"] if formset.can_delete else None,
        }

    def _line_formsets(self, request: HttpRequest, obj: Any, *, bound: bool) -> list[Any]:
        """The line inlines' formsets for `obj` (as Django's _create_formsets prefixes them): bound to the POST, or
        fresh from the database (after a save: the new rows' keys)."""
        found = []
        prefixes: dict[str, int] = {}
        for formset_class, inline in self.get_formsets_with_inlines(request, obj):  # type: ignore[attr-defined]
            prefix = formset_class.get_default_prefix()
            prefixes[prefix] = prefixes.get(prefix, 0) + 1
            if prefixes[prefix] != 1 or not prefix:
                prefix = f"{prefix}-{prefixes[prefix]}"
            kwargs = self.get_formset_kwargs(request, obj, inline, prefix)  # type: ignore[attr-defined]
            if not bound:
                kwargs = {k: v for k, v in kwargs.items() if k in ("instance", "prefix", "queryset", "form_kwargs")}
            found.append(formset_class(**kwargs))
        return found

    def _editor_lines(self, request: HttpRequest, obj: Any) -> HttpResponse:
        """A line committed without autosave: the line items checked and drawn again from what was posted (nothing
        saved); the line with errors comes back open."""
        fieldsets = self.get_fieldsets(request, obj)
        form_class = self.get_form(request, obj, change=obj is not None, fields=flatten_fieldsets(fieldsets))  # type: ignore[attr-defined]
        form = form_class(request.POST, request.FILES, instance=obj)
        form.is_valid()
        formsets = self._line_formsets(request, form.instance, bound=True)
        for formset in formsets:
            formset.is_valid()
        html = self._render_lines(request, obj, formsets)
        return JsonResponse({"ok": all(not fs.errors and not fs.non_form_errors() for fs in formsets), "lines": html})

    def _render_lines(self, request: HttpRequest, obj: Any, formsets: list[Any]) -> str:
        lines = self._editor_lines_context(request, obj, formsets)
        return "".join(
            render_to_string("ui/editor/lines.html", {"block": block, "ui_editor": {"autosave": self.ui_editor_autosave},
                                                       "opts": self.opts}, request=request)
            for block in lines
        )  # fmt: skip

    # ------------------------------------------------------------------------------------------------ after a save
    def response_add(self, request: HttpRequest, obj: Any, post_url_continue: Any = None) -> HttpResponse:
        if is_editor(request):
            return self._editor_saved(request, obj)
        return super().response_add(request, obj, post_url_continue)  # type: ignore[misc, no-any-return]

    def response_change(self, request: HttpRequest, obj: Any) -> HttpResponse:
        if is_editor(request):
            return self._editor_saved(request, obj)
        return super().response_change(request, obj)  # type: ignore[misc, no-any-return]

    def _editor_saved(self, request: HttpRequest, obj: Any) -> HttpResponse:
        """Saved through Django's change form. The editor's script gets what the page now is (its address, title,
        the time, the ui_seen token, the line items with their keys) and where to go next: the review, or the
        record's page (`redirect`, after "save" or a review with no options)."""
        action = request.POST.get(EDITOR_VAR, SAVE)
        record_url = self.ui_editor_url("change", obj.pk)
        review_url = self.ui_editor_url("review", obj.pk) if self.get_review_options(request, obj) else ""
        if not wants_json(request):
            return HttpResponseRedirect(review_url if action == REVIEW and review_url else record_url)
        seen = ""
        seen_on = getattr(self, "_ui_seen_on", None)
        if seen_on is not None and seen_on():
            form_class = self.get_form(request, obj, change=True)  # type: ignore[attr-defined]
            token = getattr(form_class(instance=obj), "ui_seen_token", None)
            seen = token() if callable(token) else ""
        return JsonResponse({
            "ok": True,
            "url": self.editor_url(obj),
            "record": record_url,
            "title": self._editor_title(obj),
            "status": self._saved_at(obj),
            "seen": seen,
            "preview": self.ui_editor_url("preview", obj.pk, "tab").removesuffix("tab/"),
            "lines": self._render_lines(request, obj, self._line_formsets(request, obj, bound=False)),
            "review": review_url if action == REVIEW else "",
            "redirect": record_url if action in (REVIEW, SAVE) else "",
        })  # fmt: skip

    # ------------------------------------------------------------------------------------------------ preview
    def preview_view(self, request: HttpRequest, tab: str, object_id: str | None = None) -> HttpResponse:
        """One tab of the preview: the saved record (GET), or what the editor's form holds (POST: nothing saved)."""
        obj = None
        if object_id is not None:
            obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
            if obj is None or not self.has_view_or_change_permission(request, obj):  # type: ignore[attr-defined]
                raise PermissionDenied
        elif not self.has_add_permission(request):  # type: ignore[attr-defined]
            raise PermissionDenied
        found = {t.slug: t for t in self.get_preview_tabs(request, obj)}
        if tab not in found:
            from django.http import Http404  # noqa: PLC0415

            raise Http404
        request._ui_editor = True  # type: ignore[attr-defined]
        if request.method == "POST":
            fieldsets = self.get_fieldsets(request, obj)
            form_class = self.get_form(request, obj, change=obj is not None, fields=flatten_fieldsets(fieldsets))  # type: ignore[attr-defined]
            form = form_class(request.POST, request.FILES, instance=obj)
            form.is_valid()  # builds the instance from what is valid (nothing is saved)
            document = form.instance
            lines = []
            for formset in self._line_formsets(request, document, bound=True):
                formset.is_valid()
                lines += [
                    f.instance for f in formset.forms
                    if f.has_changed() or not f.instance._state.adding
                    if not (formset.can_delete and f.is_valid() and f.cleaned_data.get("DELETE"))
                ]  # fmt: skip
        else:
            document = obj if obj is not None else self.model()
            lines = []
            if obj is not None:
                for inline in self._ui_line_inlines(request, obj):
                    lines += self._inline_rows(request, inline, obj)
        context = {
            "obj": document,
            "lines": lines,
            "opts": self.opts,
            **self.get_preview_context(request, document, lines),
        }
        return TemplateResponse(request, found[tab].template, context)

    def _inline_rows(self, request: HttpRequest, inline: Any, obj: Any) -> list[Any]:
        formset_class = inline.get_formset(request, obj)
        return list(formset_class(instance=obj, queryset=inline.get_queryset(request)).get_queryset())

    # ------------------------------------------------------------------------------------------------ catalogue
    def catalogue_view(self, request: HttpRequest) -> HttpResponse:
        """ "Find or add an item": the catalogue's matches for ?q= (options of the editor's search)."""
        if not (self.has_add_permission(request) or self.has_change_permission(request)):  # type: ignore[attr-defined]
            raise PermissionDenied
        query = str(request.GET.get("q", ""))[:100].strip()
        items = list(self.get_editor_catalogue(request, query))[:CATALOGUE_LIMIT]
        return TemplateResponse(request, "ui/editor/catalogue.html", {"items": items, "query": query})

    # ------------------------------------------------------------------------------------------------ review
    def review_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """The review before the document goes out: a dialog over the editor (a page when opened directly)."""
        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
        # Permission first (of no record: may they change any?): a hidden record answers as a missing one would.
        if not self.has_change_permission(request, obj):  # type: ignore[attr-defined]
            raise PermissionDenied
        if obj is None:
            return self._get_obj_does_not_exist_redirect(request, self.opts, object_id)  # type: ignore[attr-defined, no-any-return]
        options = self.get_review_options(request, obj)
        if not options:
            return HttpResponseRedirect(self.ui_editor_url("change", obj.pk))
        form_class = self.ui_review_form or _mode_form(options)
        posted = request.method == "POST"
        values = [option.value for option in options]
        asked = request.GET.get("mode")  # "Send invoice" opens the review on its choice
        form = form_class(request.POST if posted else None, initial={"mode": asked if asked in values else values[0]})
        problem = ""
        if posted and form.is_valid():
            try:
                with transaction.atomic():
                    obj = self._locked_for_review(request, obj)
                    self.review_document(request, obj, form.cleaned_data["mode"], form.cleaned_data)
            except ValidationError as error:
                problem = " ".join(error.messages)
            else:
                done = self.ui_editor_url("change", obj.pk)
                return go(done) if container_of(request) or is_htmx(request) else HttpResponseRedirect(done)
        from . import crumbs  # noqa: PLC0415
        from .pages import PageHeader  # noqa: PLC0415

        mode = form["mode"].value() or options[0].value
        title = self.get_review_title(request, obj)
        context = {
            **self.admin_site.each_context(request),
            "opts": self.opts,
            "title": title,
            "original": obj,
            "ui_review": {
                "title": title,
                "form": form,
                "panels": [{"option": o, "fields": [form[n] for n in o.fields if n in form.fields]} for o in options],
                "mode": str(mode),
                "primary": next((o.primary for o in options if o.value == str(mode)), options[0].primary),
                "problem": problem,
                "errors": [problem, *[str(e) for e in form.non_field_errors()]] if problem else form.non_field_errors(),
                "url": self.ui_editor_url("review", obj.pk),
                "back": self.editor_url(obj),
                "tabs": self.get_preview_tabs(request, obj),
                "preview_url": self.ui_editor_url("preview", obj.pk, "tab").removesuffix("tab/"),
            },
            "ui_page": PageHeader(title=title, crumbs=crumbs.within(self, request, obj)),
        }  # fmt: skip
        template = "ui/editor/review_dialog.html" if container_of(request) else "ui/editor/review.html"
        response = TemplateResponse(request, template, context)
        return invalid(response) if posted else response

    def _locked_for_review(self, request: HttpRequest, obj: Any) -> Any:
        """The record locked and read again for `review_document`: whoever may still change it, while it still has
        review options (a draft finalised meanwhile is refused with the reason, nothing done)."""
        lock_row(self.model, obj.pk)  # type: ignore[attr-defined]
        locked = self.get_object(request, str(obj.pk))  # type: ignore[attr-defined]
        if locked is None or not self.has_change_permission(request, locked):  # type: ignore[attr-defined]
            raise PermissionDenied
        if not self.get_review_options(request, locked):
            raise ValidationError(_("This %(name)s changed meanwhile and can't be reviewed now.")
                                  % {"name": self.opts.verbose_name})  # type: ignore[attr-defined]  # fmt: skip
        return locked

    # ------------------------------------------------------------------------------------------------ duplicate
    def duplicate_view(self, request: HttpRequest, object_id: str) -> HttpResponse:
        """POST: a copy of the record (`duplicate_object`), then the copy's editor (or its page)."""
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
        # Permission first (of no record: may they view any?): a hidden record answers as a missing one would.
        if not (self.has_add_permission(request) and self.has_view_or_change_permission(request, obj)):  # type: ignore[attr-defined]
            raise PermissionDenied
        if obj is None:
            return self._get_obj_does_not_exist_redirect(request, self.opts, object_id)  # type: ignore[attr-defined, no-any-return]
        with transaction.atomic():
            copy = self.duplicate_object(request, obj)
            self.log_addition(request, copy, [{"added": {}}])  # type: ignore[attr-defined]
        target = self.editor_url(copy) if self.ui_editor else self.ui_editor_url("change", copy.pk)
        return go(target) if is_htmx(request) else HttpResponseRedirect(target)


def _copy_of(source: Any, form_fields: Any) -> Any:
    """A new row of the source's model with the source's values for the fields a form sets (`form_fields`), except
    unique fields and files."""
    return type(source)(**{
        f.attname: getattr(source, f.attname) for f in source._meta.concrete_fields
        if f.name in form_fields and not f.primary_key and not f.unique and not isinstance(f, models.FileField)
    })  # fmt: skip


class _Refused(Exception):
    """The locked record may no longer be changed on the editor (UIEditorMixin.get_object)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _mode_form(options: list[ReviewOption]) -> type[forms.Form]:
    """The review form when the admin names none: the choice only."""
    from django import forms  # noqa: PLC0415

    choices = [(o.value, o.label) for o in options]
    return type("ReviewForm", (forms.Form,), {"mode": forms.ChoiceField(choices=choices, widget=forms.RadioSelect)})
