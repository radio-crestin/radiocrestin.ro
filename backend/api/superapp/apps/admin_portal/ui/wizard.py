"""Status wizards (themes/dashboard/DESIGN_SYSTEM.md §9 "Wizard"): a change of status with
a consequence (mark an invoice paid, void it) asked step by step in a drawer, each step one Django form. The showcase's
invoices have one (example/superapp/apps/showcase/admin/invoice_wizard.py).

    class InvoiceStatus(Wizard):
        eyebrow = _("Change invoice status")

        def steps(self, answers):           # the path so far: it may branch on earlier answers
            path = [Step("mark", _("Mark invoice as"), MarkForm)]
            if answered(answers, "mark", "status") == "void":
                path.append(Step("void", _("Mark invoice as void"), NoteForm, summary=True,
                                 notice=_("Voiding is permanent.")))
            return path

        def summary(self, answers):         # the last step's summary column
            return {"title": str(self.obj), "from": ..., "to": ..., "rows": [(label, value)]}

        def done(self, answers):            # the change itself (a service), in one transaction
            invoices.void(self.obj.pk, note=answers["void"]["note"], request=self.request)

    class InvoiceAdmin(SuperAppModelAdmin):
        ui_wizards = {"status": InvoiceStatus}

        def get_object_actions(self, request, obj):     # "Void invoice" opens at the void step
            return [*super().get_object_actions(request, obj),
                    self.wizard_action(request, obj, "status", _("Void invoice"), answers={"mark__status": "void"})]

`<pk>/wizard/<name>/` (`<app>_<model>_wizard`) is the wizard: the record's page opens it in the drawer (an
ObjectAction with container "drawer": `wizard_action`; ui/containers.py); opened directly it is a page. Each step
answers a container frame (ui/containers/frame.html) of 385 px ("sm"), 730 px ("md") on a step with the summary
column; the drawer follows. The header says "Change invoice status · Step 2 of 3"; the footer Back (Cancel on
the first step), Next, and Confirm on the last. Earlier answers travel as hidden fields and are checked again on
Confirm, so nothing is kept between requests; Confirm locks the record and asks `disabled_reason()` again on it.
`?<step>-<field>=value` answers a step in advance: the wizard opens at the first step left (Back still goes to the
first).

A step with errors comes back with them under their fields, the focus on the first (422, `containers.invalid`).
Confirm runs `done`; a ValidationError from it shows above the form. Then the container closes and the page draws
the record again (`containers.saved()`); opened as a page it goes back to the record's page. Only whoever may change
the record may use it, and only while `disabled_reason()` says nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import NoReverseMatch, path, reverse
from django.utils.http import urlencode
from django.utils.translation import gettext, gettext_lazy

from .containers import container_of, invalid, saved, widget_media
from .seen import lock_row

if TYPE_CHECKING:
    from django import forms
    from django.http import HttpRequest
    from django.utils.functional import Promise

    type Text = str | Promise

STEP_VAR, GO_VAR = "_wizard_step", "_wizard_go"
NEXT, BACK, CONFIRM = "next", "back", "confirm"


@dataclass(frozen=True)
class Step:
    """One step: its name (the form's prefix), its title, its form; `summary` widens the drawer with the summary
    column; `notice` is a caution pinned above the footer ("Voiding is permanent.")."""

    name: str
    title: Text
    form_class: type[forms.BaseForm]
    summary: bool = False
    notice: Text = ""


class Wizard:
    """A status change in steps on one record (see the module's docstring)."""

    eyebrow: ClassVar[Text] = gettext_lazy("Change status")
    confirm_label: ClassVar[Text] = gettext_lazy("Confirm")

    def __init__(self, model_admin: Any, request: HttpRequest, obj: Any) -> None:
        self.model_admin = model_admin
        self.request = request
        self.obj = obj

    def steps(self, answers: dict[str, dict[str, Any]]) -> list[Step]:
        raise NotImplementedError

    def get_form_kwargs(self, step: Step, answers: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """More arguments for a step's form (its `initial`, the record)."""
        return {}

    def summary(self, answers: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
        """The summary column of a `summary` step: {"title", "from": (tone, text), "to": (tone, text),
        "rows": [(label, value)], "events": [text]}."""
        return None

    def disabled_reason(self) -> str | None:
        return None

    def done(self, answers: dict[str, dict[str, Any]]) -> None:
        raise NotImplementedError


class UIWizardMixin:
    """The admin's status wizards (`ui_wizards = {"status": WizardClass}`) at `<pk>/wizard/<name>/`."""

    ui_wizards: ClassVar[dict[str, type[Wizard]]] = {}

    opts: Any
    admin_site: Any

    def get_urls(self) -> list[Any]:
        urls: list[Any] = super().get_urls()  # type: ignore[misc]
        if not self.ui_wizards:
            return urls
        from functools import update_wrapper  # noqa: PLC0415

        def view(*args: Any, **kwargs: Any) -> Any:
            return self.admin_site.admin_view(self.wizard_view)(*args, **kwargs)

        view.model_admin = self  # type: ignore[attr-defined]
        name = f"{self.opts.app_label}_{self.opts.model_name}_wizard"
        return [path("<path:object_id>/wizard/<slug:name>/", update_wrapper(view, self.wizard_view), name=name), *urls]

    def wizard_url(self, obj: Any, name: str, **answers: Any) -> str:
        """The wizard's address, with steps answered in advance (`mark__status="paid"` → ?mark-status=paid)."""
        try:
            url = reverse(f"{self.admin_site.name}:{self.opts.app_label}_{self.opts.model_name}_wizard",
                          args=(obj.pk, name))  # fmt: skip
        except NoReverseMatch:
            return ""
        query = {key.replace("__", "-", 1): value for key, value in answers.items()}
        return f"{url}?{urlencode(query)}" if query else url

    def wizard_action(self, request: HttpRequest, obj: Any, name: str, label: Text, **options: Any) -> Any:
        """The wizard as an ObjectAction for get_object_actions (container "drawer"), disabled with its reason when
        it can't run; `answers` (a dict) answers steps in advance, the rest are ObjectAction's own arguments."""
        from .record_actions import ObjectAction  # noqa: PLC0415

        answers = options.pop("answers", {})
        wizard = self.ui_wizards[name](self, request, obj)
        reason = wizard.disabled_reason()
        options.setdefault("size", "sm")
        return ObjectAction(label, self.wizard_url(obj, name, **answers), container="drawer",
                            disabled_reason=reason, **options)  # fmt: skip

    def wizard_view(self, request: HttpRequest, object_id: str, name: str) -> HttpResponse:
        wizard_class = self.ui_wizards.get(name)
        if wizard_class is None:
            raise Http404
        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]
        # Permission first, as Django's change view (of no record: may they change any?): a record this person may
        # not change answers as a missing one would, never "doesn't exist" for one and 403 for the other.
        if not self.has_change_permission(request, obj):  # type: ignore[attr-defined]
            raise PermissionDenied
        if obj is None:
            return self._get_obj_does_not_exist_redirect(request, self.opts, object_id)  # type: ignore[attr-defined, no-any-return]
        wizard = wizard_class(self, request, obj)
        return _Run(self, request, obj, wizard, name).respond()


class _Run:
    """One request of a wizard: which step to show, with which forms."""

    def __init__(self, model_admin: Any, request: HttpRequest, obj: Any, wizard: Wizard, name: str) -> None:
        self.model_admin = model_admin
        self.request = request
        self.obj = obj
        self.wizard = wizard
        self.name = name
        self.posted = request.method == "POST"
        self.data = request.POST if self.posted else request.GET
        self.record_url = reverse(f"{model_admin.admin_site.name}:{model_admin.opts.app_label}_"
                                  f"{model_admin.opts.model_name}_change", args=(obj.pk,))  # fmt: skip

    def form(self, step: Step, answers: dict[str, dict[str, Any]], *, bound: bool | None = None) -> Any:
        """The step's form; bound when the request carries its fields (None), always (True: the step just posted,
        an empty choice included) or never (False)."""
        has_data = bound if bound is not None else any(key.startswith(f"{step.name}-") for key in self.data)
        kwargs = {"prefix": step.name, **self.wizard.get_form_kwargs(step, answers)}
        return step.form_class(self.data if has_data else None, **kwargs)

    def shown_form(self, step: Step, answers: dict[str, dict[str, Any]], *, show_errors: bool) -> Any:
        """The step's form to show: bound (its errors) after a submit of it; a step answered before (Back, or Next
        again) shows what was chosen as its starting values, without errors; else a fresh form."""
        bound = self.form(step, answers)
        if show_errors and bound.is_bound:
            return bound
        if bound.is_bound and bound.is_valid():
            kwargs = {"prefix": step.name, **self.wizard.get_form_kwargs(step, answers)}
            kwargs["initial"] = {**kwargs.get("initial", {}), **bound.cleaned_data}
            return step.form_class(**kwargs)
        return self.form(step, answers, bound=False)

    def walk(self, stop: str | None = None) -> tuple[list[Step], dict[str, dict[str, Any]], int]:
        """The path and the answers of the steps before `stop` (else of every step answered and valid), and the index
        of the step to show."""
        answers: dict[str, dict[str, Any]] = {}
        index = 0
        while True:
            path_now = self.wizard.steps(answers)
            if index >= len(path_now):
                return path_now, answers, len(path_now) - 1
            step = path_now[index]
            if step.name == stop:
                return path_now, answers, index
            form = self.form(step, answers)
            if not form.is_bound or not form.is_valid():
                return path_now, answers, index
            answers[step.name] = form.cleaned_data
            index += 1

    def respond(self) -> HttpResponse:
        reason = self.wizard.disabled_reason()
        if reason:
            return self.render(self.wizard.steps({}), {}, 0, problem=reason, blocked=True)
        if not self.posted:
            path_now, answers, index = self.walk()
            return self.render(path_now, answers, index, show_errors=False)
        current = str(self.data.get(STEP_VAR, ""))
        go = str(self.data.get(GO_VAR, NEXT))
        path_now, answers, index = self.walk(stop=current)
        if index >= len(path_now) or path_now[index].name != current:
            return self.render(path_now, answers, index, show_errors=False)  # an earlier step is wrong: there
        if go == BACK:
            back = max(index - 1, 0)
            answers = {k: v for k, v in answers.items() if k in {s.name for s in path_now[:back]}}
            return self.render(path_now, answers, back, show_errors=False)
        step = path_now[index]
        form = self.form(step, answers, bound=True)
        if not form.is_valid():
            return invalid(self.render(path_now, answers, index, current_form=form))
        answers[step.name] = form.cleaned_data
        path_now = self.wizard.steps(answers)
        if go != CONFIRM or index < len(path_now) - 1:
            return self.render(path_now, answers, min(index + 1, len(path_now) - 1), show_errors=False)
        try:
            with transaction.atomic():
                self.lock_again()
                self.wizard.done(answers)
        except ValidationError as error:
            return invalid(self.render(path_now, answers, index, current_form=form, problem=" ".join(error.messages)))
        if container_of(self.request):
            return saved()
        return HttpResponseRedirect(self.record_url)

    def lock_again(self) -> None:
        """Inside Confirm's transaction: the record locked and read again, and asked again (whoever may change it,
        `disabled_reason()`): the first read showed the steps, the locked record decides the change (an invoice
        paid meanwhile isn't voided)."""
        admin = self.model_admin
        lock_row(admin.model, self.obj.pk)
        locked = admin.get_object(self.request, str(self.obj.pk))
        if locked is None or not admin.has_change_permission(self.request, locked):
            raise PermissionDenied
        self.obj = self.wizard.obj = locked
        reason = self.wizard.disabled_reason()
        if reason:
            raise ValidationError(str(reason))

    def render(  # noqa: PLR0913 - one call per way a step is shown
        self, path_now: list[Step], answers: dict[str, dict[str, Any]], index: int, *, current_form: Any = None,
        show_errors: bool = True, problem: str = "", blocked: bool = False,
    ) -> HttpResponse:  # fmt: skip
        from . import crumbs  # noqa: PLC0415
        from .pages import PageHeader  # noqa: PLC0415

        step = path_now[index]
        form = current_form if current_form is not None else self.shown_form(step, answers, show_errors=show_errors)
        kept = [
            (key, value) for key, values in self.data.lists() for value in values
            if "-" in key and not key.startswith(f"{step.name}-") and key.split("-", 1)[0] in self._step_names(answers)
        ]  # fmt: skip
        summary = self.wizard.summary(answers) if step.summary else None
        last = index == len(path_now) - 1
        admin = self.model_admin
        errors = [problem] if problem else []
        if not blocked:
            errors += [str(error) for error in form.non_field_errors()]
        where = gettext("Step %(number)d of %(count)d") % {"number": index + 1, "count": len(path_now)}
        context = {
            **admin.admin_site.each_context(self.request),
            "opts": admin.opts,
            "title": step.title,
            "original": self.obj,
            "ui_wizard": {
                "eyebrow": self.wizard.eyebrow,
                "heading": f"{self.wizard.eyebrow} · {where}",
                "step": step,
                "number": index + 1,
                "count": len(path_now),
                "form": form,
                "media": widget_media(form),
                "kept": kept,
                "summary": summary,
                "size": "md" if summary else "sm",
                "errors": errors,
                "invalid": bool(form.is_bound and form.errors) or bool(problem),
                "last": last,
                "first": index == 0,
                "confirm": self.wizard.confirm_label,
                "problem": problem,
                "blocked": blocked,
                "url": self.request.path,
                "record_url": self.record_url,
                "container": bool(container_of(self.request)),
            },
            "ui_page": PageHeader(title=str(step.title), crumbs=crumbs.within(admin, self.request, self.obj)),
        }  # fmt: skip
        template = "ui/wizard/body.html" if container_of(self.request) else "ui/wizard/page.html"
        return TemplateResponse(self.request, template, context)

    def _step_names(self, answers: dict[str, dict[str, Any]]) -> set[str]:
        """Every step the wizard can show (its answers travel along, so Back then Next keeps them)."""
        names = set()
        for step in self.wizard.steps(answers):
            names.add(step.name)
        for key in self.data:
            names.add(str(key).split("-", 1)[0])
        return {name for name in names if not name.startswith("_")}


def answered(answers: dict[str, dict[str, Any]], step: str, name: str, default: Any = None) -> Any:
    """An answer of an earlier step (`answered(answers, "mark", "status")`)."""
    return answers.get(step, {}).get(name, default)


__all__ = ["Step", "UIWizardMixin", "Wizard", "answered"]
