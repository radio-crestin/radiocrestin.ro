"""The project's URLs plus an admin site for test_containers: groups (a collapsed section, an inline of members),
users (archived by is_active, a read-only field), permissions (a foreign key a parent's "+" locks) and content types
(created from a picker); a group whose widget brings a script and a stylesheet, and users with dates
(scripted_test); users with Django's own two-box selector and calendar (django_widgets_test)."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import path
from unfold.sites import UnfoldAdminSite

from superapp.urls import urlpatterns as project_urlpatterns

from ..admin import SuperAppModelAdmin, SuperAppTabularInline


class MembersInline(SuperAppTabularInline):
    model = get_user_model().groups.through
    extra = 0
    ui_summary_fields = ("user",)


class ContainerGroupAdmin(SuperAppModelAdmin):
    search_fields = ("name",)
    fieldsets = (
        ("Group", {"fields": ("name",)}),
        ("Access", {"fields": ("permissions",), "classes": ("collapse",)}),
    )
    inlines = [MembersInline]


class ContainerUserAdmin(SuperAppModelAdmin):
    fieldsets = (
        ("Account", {"fields": ("username", "email", "is_active", "date_joined")}),
        ("Name", {"fields": (("first_name", "last_name"),)}),
    )
    readonly_fields = ("date_joined",)
    ui_archive_field = "is_active"
    ui_archive_text = "Archived people can't sign in."


class ContainerPermissionAdmin(SuperAppModelAdmin):
    fields = ("name", "content_type", "codename")


class ContainerContentTypeAdmin(SuperAppModelAdmin):
    fields = ("app_label", "model")


class ScriptedWidget(forms.TextInput):
    class Media:
        js = ("shop/widget.js",)
        css = {"all": ("shop/widget.css",)}


class ScriptedGroupAdmin(SuperAppModelAdmin):
    fields = ("name",)
    search_fields = ("name",)
    ui_list = False  # Django's (Unfold's) own list
    formfield_overrides = {}

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "name":
            kwargs["widget"] = ScriptedWidget()
        return super().formfield_for_dbfield(db_field, request, **kwargs)


containers_site = UnfoldAdminSite(name="containers_test")
containers_site.register(Group, ContainerGroupAdmin)
containers_site.register(get_user_model(), ContainerUserAdmin)
containers_site.register(Permission, ContainerPermissionAdmin)
containers_site.register(ContentType, ContainerContentTypeAdmin)
class DatedUserAdmin(SuperAppModelAdmin):
    fields = ("username", "date_joined", "last_login")


scripted_site = UnfoldAdminSite(name="scripted_test")
scripted_site.register(Group, ScriptedGroupAdmin)
scripted_site.register(get_user_model(), DatedUserAdmin)


class DjangoWidgetsUserAdmin(SuperAppModelAdmin):
    fields = ("username", "groups", "date_joined")
    filter_horizontal = ("groups",)
    ui_native_dates = False


django_widgets_site = UnfoldAdminSite(name="django_widgets_test")
django_widgets_site.register(get_user_model(), DjangoWidgetsUserAdmin)

urlpatterns = [
    path("containers-test/", containers_site.urls),
    path("scripted-test/", scripted_site.urls),
    path("django-widgets-test/", django_widgets_site.urls),
    *project_urlpatterns,
]
