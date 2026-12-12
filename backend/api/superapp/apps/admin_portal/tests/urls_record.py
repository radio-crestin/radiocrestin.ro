"""The project's URLs plus throwaway admin sites for the record page (test_record_page): object actions, related
modules, notes and the timeline."""

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.http import HttpResponse
from django.urls import path
from unfold.decorators import action
from unfold.enums import ActionVariant
from unfold.sites import UnfoldAdminSite

from superapp.urls import urlpatterns as project_urlpatterns

from ..admin import SuperAppModelAdmin, SuperAppTabularInline
from ..ui.admin import confirm_dialog
from ..ui.models import ColumnChoice
from ..ui.record_actions import ObjectAction


class ActionsGroupAdmin(SuperAppModelAdmin):
    """Groups with Unfold detail actions of every kind: a primary one, a POST one, a dialog, a destructive one and a
    group of two."""

    post_only_actions = True
    actions_detail = [
        "send",
        "approve",
        "rename",
        "wipe",
        {"title": "Change status", "items": ["open_group", "close_group"]},
    ]
    ui_notes = True

    @action(description="Approve group", variant=ActionVariant.PRIMARY, permissions=["change"])
    def approve(self, request, object_id):
        return HttpResponse("approved")

    @action(description="Send group")
    def send(self, request, object_id):
        return HttpResponse("sent")

    @action(description="Rename group", dialog=confirm_dialog("Rename group?", "Rename group"))
    def rename(self, request, object_id, form=None):
        return HttpResponse("renamed")

    @action(description="Wipe group", variant=ActionVariant.DANGER, permissions=["delete"])
    def wipe(self, request, object_id):
        return HttpResponse("wiped")

    @action(description="Open group")
    def open_group(self, request, object_id):
        return HttpResponse("opened")

    @action(description="Close group")
    def close_group(self, request, object_id):
        return HttpResponse("closed")


class StateGroupAdmin(SuperAppModelAdmin):
    """Actions that follow the record: "Publish" only for a group named "Draft …", disabled for an empty name."""

    def get_object_actions(self, request, obj):
        actions = super().get_object_actions(request, obj)
        if obj.name.startswith("Draft"):
            actions.insert(0, ObjectAction("Publish group", f"/publish/{obj.pk}/", kind="primary", container="post"))
        else:
            actions.insert(0, ObjectAction("Unpublish group", "", disabled_reason="Published groups stay published."))
        return actions


USERNAME = get_user_model().USERNAME_FIELD


class RelatedUserAdmin(SuperAppModelAdmin):
    """People, scoped as a project scopes them: names starting "secret" are never in its queryset, and one starting
    "private" may not be viewed (an object permission)."""

    list_display = (USERNAME, "is_active")

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(**{f"{USERNAME}__startswith": "secret"})

    def has_view_permission(self, request, obj=None):
        if obj is not None and str(getattr(obj, USERNAME)).startswith("private"):
            return False
        return super().has_view_permission(request, obj)


class MembershipInline(SuperAppTabularInline):
    model = get_user_model().groups.through
    extra = 0


class RelatedGroupAdmin(SuperAppModelAdmin):
    """A group's people as a related table (`ui_related`) and as an inline."""

    ui_related = ("user_set",)
    inlines = (MembershipInline,)


class HiddenInline(MembershipInline):
    def has_view_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class HiddenInlineGroupAdmin(SuperAppModelAdmin):
    inlines = (HiddenInline,)


class MetaColumnAdmin(SuperAppModelAdmin):
    """A JSON field as the record's metadata (`ui_metadata_field`)."""

    fields = ("user", "page", "hidden")
    ui_metadata_field = "hidden"


class HiddenMetaColumnAdmin(MetaColumnAdmin):
    fields = ("user", "page")


class ReadonlyMetaColumnAdmin(MetaColumnAdmin):
    readonly_fields = ("hidden",)


actions_site = UnfoldAdminSite(name="record_actions_test")
actions_site.register(Group, ActionsGroupAdmin)
actions_site.register(LogEntry, SuperAppModelAdmin)
state_site = UnfoldAdminSite(name="record_state_test")
state_site.register(Group, StateGroupAdmin)
related_site = UnfoldAdminSite(name="record_related_test")
related_site.register(Group, RelatedGroupAdmin)
related_site.register(get_user_model(), RelatedUserAdmin)
hidden_inline_site = UnfoldAdminSite(name="record_hidden_inline_test")
hidden_inline_site.register(Group, HiddenInlineGroupAdmin)
meta_site = UnfoldAdminSite(name="record_meta_test")
meta_site.register(ColumnChoice, MetaColumnAdmin)
hidden_meta_site = UnfoldAdminSite(name="record_hidden_meta_test")
hidden_meta_site.register(ColumnChoice, HiddenMetaColumnAdmin)
readonly_meta_site = UnfoldAdminSite(name="record_readonly_meta_test")
readonly_meta_site.register(ColumnChoice, ReadonlyMetaColumnAdmin)

urlpatterns = [
    path("record-actions-test/", actions_site.urls),
    path("record-state-test/", state_site.urls),
    path("record-related-test/", related_site.urls),
    path("record-hidden-inline-test/", hidden_inline_site.urls),
    path("record-meta-test/", meta_site.urls),
    path("record-hidden-meta-test/", hidden_meta_site.urls),
    path("record-readonly-meta-test/", readonly_meta_site.urls),
    *project_urlpatterns,
]
