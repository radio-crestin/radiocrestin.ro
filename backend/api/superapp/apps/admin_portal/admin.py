from functools import update_wrapper
from typing import Any

from admin_confirm import AdminConfirmMixin
from django.db import models
from django.db.models import ForeignKey
from django.forms import ModelChoiceField
from django.http import HttpRequest
from django.urls import URLPattern, path, reverse
from django_svelte_jsoneditor.widgets import SvelteJSONEditorWidget
from import_export.admin import ImportExportModelAdmin
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.contrib.forms.widgets import WysiwygWidget
from unfold.dataclasses import UnfoldAction
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldBooleanSwitchWidget

from .audit.admin_mixin import AuditAdminMixin
from .autocomplete import CachedAutocompleteForeignKeyMixins
from .db_fields import ChainedForeignKey
from .post_actions import PostOnlyActionsMixin, runs_on_post
from .ui.data_exchange import DataExchangeAdminMixin
from .ui.model_admin import ThemeAdminMixin
from .widgets import ChainedAdminSelect, SecretInput, SecretTextarea


class SuperAppModelAdmin(
    PostOnlyActionsMixin,
    AuditAdminMixin,
    ThemeAdminMixin,
    DataExchangeAdminMixin,
    AdminConfirmMixin,
    ModelAdmin,
    ImportExportModelAdmin,
):
    # ThemeAdminMixin: the admin theme's list, record page and add dialog, the searchable selector, short save
    # messages and stale-save protection (ui/model_admin.py, README.md "Admin theme"); each turns itself off where
    # the admin needs Unfold's own page (ui/policy.py) or says so itself (ui_list, ui_detail, ui_add_dialog = False).
    # DataExchangeAdminMixin: django-import-export's import and export with bounded formats, the upload kept in the
    # database, plain Django permissions and the audit trail (ui/data_exchange.py, README.md "Import and export").
    # Rendering a list row costs ~2.5 ms on the production CPUs: 100 rows (Django's
    # default) made plain list pages take 200-400 ms. An admin can still set its own.
    list_per_page = 25
    actions_hidden = ()
    # Field names whose values are credentials (API keys, tokens, service
    # account JSON). They render masked by default with reveal/copy buttons.
    secret_fields = ()
    formfield_overrides = {
        # models.TextField: {
        #     "widget": WysiwygWidget,
        # },
        models.JSONField: {
            "widget": SvelteJSONEditorWidget,
        },
        models.FileField: {
            "widget": UnfoldAdminFileFieldWidget,
        },
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Boolean fields render as switches. Set once per admin instance (unfold's __init__ has already merged
        # formfield_overrides into a fresh dict) instead of rewriting the shared instance on every changeform request.
        self.formfield_overrides = {
            **self.formfield_overrides,
            models.BooleanField: {"widget": UnfoldBooleanSwitchWidget},
        }

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in (self.secret_fields or ()) and "widget" not in kwargs:
            if isinstance(db_field, models.TextField | models.JSONField):
                kwargs["widget"] = SecretTextarea
            else:
                kwargs["widget"] = SecretInput
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def formfield_for_foreignkey(self, db_field: ForeignKey, request: HttpRequest, **kwargs) -> ModelChoiceField | None:
        db = kwargs.get("using")

        if isinstance(db_field, ChainedForeignKey):
            kwargs["widget"] = ChainedAdminSelect(db_field, self.admin_site, using=db)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        custom_html_fields = [
            attr
            for attr in dir(self)
            if hasattr(getattr(self, attr), "custom_html_field") and getattr(self, attr).custom_html_field
        ]

        return tuple(readonly_fields) + tuple(custom_html_fields)

    def get_actions_hidden(self, request: HttpRequest) -> list[UnfoldAction]:
        return self._filter_unfold_actions_by_permissions(request, self._get_base_actions_hidden())

    def _get_base_actions_hidden(self) -> list[UnfoldAction]:
        """
        Returns all available detail actions, prior to any filtering
        """
        return [self.get_unfold_action(action) for action in self.actions_hidden or []]

    def get_actions_detail(self, request: HttpRequest, object_id: int | str | None = None) -> list[UnfoldAction]:
        return self._filter_unfold_actions_by_permissions(request, self._get_base_actions_detail(), object_id)

    def get_actions_submit_line(self, request: HttpRequest, object_id: int | str | None = None) -> list[UnfoldAction]:
        return self._filter_unfold_actions_by_permissions(request, self._get_base_actions_submit_line(), object_id)

    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, bool] | None = None,
    ) -> Any:
        if extra_context is None:
            extra_context = {}

        actions = []
        if object_id:
            for action in self.get_actions_detail(request, object_id=object_id):
                actions.append(
                    {
                        "title": action.description,
                        "attrs": action.method.attrs,
                        "path": reverse(f"{self.admin_site.name}:{action.action_name}", args=(object_id,)),
                    }
                )
            for action in self.get_actions_hidden(request):
                actions.append(
                    {
                        "title": action.description,
                        "attrs": action.method.attrs,
                        "path": reverse(f"{self.admin_site.name}:{action.action_name}", args=(object_id,)),
                    }
                )

        extra_context.update(
            {
                "actions_submit_line": self.get_actions_submit_line(
                    request, object_id=object_id if object_id is not None else None
                ),
                "actions_detail": actions,
            }
        )

        return super().changeform_view(request, object_id, form_url, extra_context)

    def get_urls(self) -> list[URLPattern]:
        urls = super().get_urls()

        action_hidden_urls = []
        for action in self._get_base_actions_hidden():
            view = self._hidden_action_view(action.method)
            if self.post_only_actions_enabled() and runs_on_post(action.method):
                # Built here, not by unfold, so the POST-only guard in super().get_urls() never sees them.
                view = self._post_only(view, action)
            action_hidden_urls.append(
                path(f"<path:object_id>/{action.path.removesuffix('/')}/", view, name=action.action_name)
            )
        # Before the admin's own URLs: its catch-all <path:object_id>/ redirect would swallow them otherwise.
        return action_hidden_urls + urls

    def _hidden_action_view(self, method):
        """An ``actions_hidden`` method as an admin view (login, staff check, CSRF), like unfold's action URLs."""

        def view(*args, **kwargs):
            return self.admin_site.admin_view(method)(*args, **kwargs)

        view.model_admin = self
        return update_wrapper(view, method)

    def get_changelist(self, request, **kwargs):
        """
        Return the ChangeList class for use on the changelist page: the theme's (tabs, chips, pages) on its list
        page, Django's plain one otherwise.
        """
        from django.contrib.admin.views.main import ChangeList

        if self.ui_list:
            return super().get_changelist(request, **kwargs)
        return ChangeList

    def get_inline_formsets(self, request, formsets, inline_instances, obj=None):
        inline_formsets = super().get_inline_formsets(request, formsets, inline_instances, obj)
        for inline, formset in zip(inline_instances, inline_formsets, strict=False):
            if hasattr(inline, "display_copy_action"):
                formset.display_copy_action = inline.display_copy_action
            if hasattr(inline, "display_paste_action"):
                formset.display_paste_action = inline.display_paste_action
        return inline_formsets


def superapp_model_admin_factory(name, argnames, base_class=SuperAppModelAdmin):
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            # here, the argnames variable is the one passed to the
            # ClassFactory call
            if key not in argnames:
                raise TypeError(f"Argument {key} not valid for {self.__class__.__name__}")
            setattr(self, key, value)
        base_class.__init__(self, name[: -len("Class")])

    newclass = type(name, (base_class,), {"__init__": __init__})
    return newclass


class SuperAppTabularInline(CachedAutocompleteForeignKeyMixins, TabularInline):
    # unfold's tabular inline (included unchanged) plus the CSV copy/paste buttons of inlines that set
    # display_copy_action / display_paste_action.
    template = "admin_portal/edit_inline/tabular.html"

    class Media:
        js = ("admin_portal/js/tabular_inline_import_export.js",)


class SuperAppStackedInline(CachedAutocompleteForeignKeyMixins, StackedInline):
    pass


# The audit trail's page, registered when Django's admin autodiscovery imports this module (it needs the classes above).
from .audit import admin as audit_admin  # noqa: E402, F401
