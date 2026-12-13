"""Admin of directory sign-in: the one connection row with its group mappings, and the connection test.

Only while the project turns directory sign-in on (SUPERAPP_DIRECTORY_SIGN_IN, directory/config.py sign_in_on): off,
the admin lists no such model, its pages answer 404 and nobody may view or change the row, whose data stays.
"""

from functools import wraps

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models
from django.http import Http404
from django.template.response import TemplateResponse
from django.urls import URLPattern, path
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline
from unfold.decorators import display
from unfold.widgets import UnfoldAdminSelectWidget, UnfoldAdminTextareaWidget, UnfoldAdminTextInputWidget

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from . import roles
from .admin_exchange import NoImportExport
from .directory.config import sign_in_on, urls_of
from .models import DirectoryConnection, DirectoryGroup


def only_while_on(view):
    """``view``, answering 404 while directory sign-in is off in the project."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not sign_in_on():
            raise Http404
        return view(request, *args, **kwargs)

    return wrapper


class DirectoryGroupForm(forms.ModelForm):
    class Meta:
        model = DirectoryGroup
        fields = ["group_dn", "role"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        choices = [("", _("No role (may sign in)"))] + (roles.choices() if roles.enabled() else [])
        current = self.initial.get("role") or (self.instance.role if self.instance else "")
        if current and current not in dict(choices):
            choices.append((current, _("%(role)s (not declared)") % {"role": current}))
        self.fields["role"] = forms.ChoiceField(
            label=_("role"), choices=choices, required=False, widget=UnfoldAdminSelectWidget
        )


class DirectoryGroupInlineFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if not self.instance.enabled:
            return
        kept = [
            form
            for form in self.forms
            if getattr(form, "cleaned_data", None)
            and not form.cleaned_data.get("DELETE")
            and form.cleaned_data.get("group_dn")
        ]
        if not kept:
            raise ValidationError(_("Map at least one directory group: only members of a mapped group sign in."))


class DirectoryGroupInline(TabularInline):
    model = DirectoryGroup
    form = DirectoryGroupForm
    formset = DirectoryGroupInlineFormSet
    extra = 0
    verbose_name = _("group that may sign in")
    verbose_name_plural = _("groups that may sign in (the highest role wins)")


@admin.register(DirectoryConnection, site=superapp_admin_site)
class DirectoryConnectionAdmin(NoImportExport, SuperAppModelAdmin):
    inlines = [DirectoryGroupInline]
    secret_fields = ("bind_password",)
    formfield_overrides = {
        **SuperAppModelAdmin.formfield_overrides,
        models.TextField: {"widget": UnfoldAdminTextareaWidget(attrs={"rows": 3})},
    }
    fieldsets = (
        (None, {"fields": ("enabled",)}),
        (_("Servers"), {"fields": ("server_urls", "start_tls", "ca_certificate", "timeout_seconds")}),
        (_("Service account"), {"fields": ("bind_dn", "bind_password")}),
        (_("Users and groups"), {"fields": ("kind", "user_base", "user_filter", "group_base", "nested_groups")}),
    )
    change_form_template = "authentication/directory/change_form.html"
    list_display = ["__str__", "display_enabled", "display_servers", "kind", "display_groups"]

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name in ("bind_dn", "user_base", "group_base", "user_filter") and "widget" not in kwargs:
            kwargs["widget"] = UnfoldAdminTextInputWidget(attrs={"class": "font-mono"})
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def has_module_permission(self, request):
        return sign_in_on() and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return sign_in_on() and super().has_view_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return sign_in_on() and super().has_change_permission(request, obj)

    def has_add_permission(self, request):
        return sign_in_on() and super().has_add_permission(request) and not DirectoryConnection.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False  # turned off with "directory sign-in on", never deleted

    @display(description=_("directory sign-in"), label={_("on"): "success", _("off"): "info"})
    def display_enabled(self, obj):
        return _("on") if obj.enabled else _("off")

    @display(description=_("servers"))
    def display_servers(self, obj):
        return ", ".join(urls_of(obj.server_urls)) or "-"

    @display(description=_("groups that may sign in"))
    def display_groups(self, obj):
        return obj.groups.count()

    def get_urls(self):
        test = self.admin_site.admin_view(self.test_view)
        found = [path("<int:pk>/test/", test, name="authentication_directoryconnection_test"), *super().get_urls()]
        for pattern in found:
            if isinstance(pattern, URLPattern):
                pattern.callback = only_while_on(pattern.callback)
        return found

    def test_view(self, request, pk):
        """Tests the saved connection step by step, optionally for one email (who it finds and what it would allow)."""
        from .directory.diagnose import diagnose

        connection = DirectoryConnection.objects.filter(pk=pk).first()
        if connection is None or not self.has_change_permission(request, connection):
            raise PermissionDenied
        email = (request.POST.get("email") or "").strip() if request.method == "POST" else ""
        steps = diagnose(connection, email) if request.method == "POST" else []
        context = {
            **self.admin_site.each_context(request),
            "title": _("Test the directory connection"),
            "opts": self.model._meta,
            "original": connection,
            "email": email,
            "steps": steps,
            "tested": request.method == "POST",
            "passed": bool(steps) and all(step.ok for step in steps),
        }
        return TemplateResponse(request, "authentication/directory/test.html", context)
