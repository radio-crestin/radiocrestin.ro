"""The project's URLs plus throwaway admin sites, for test_post_actions, test_inline_copy_paste, test_search,
test_audit, test_theme, test_ui_inputs and test_ui_exchange."""

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.urls import path
from import_export import resources
from unfold.decorators import action, display
from unfold.enums import ActionVariant
from unfold.sites import UnfoldAdminSite

from superapp.urls import urlpatterns as project_urlpatterns

from ..admin import SuperAppModelAdmin, SuperAppTabularInline
from ..utils.post_actions import shows_own_page

CALLS: list[str] = []


class GroupActionsAdmin(SuperAppModelAdmin):
    post_only_actions = True
    actions_list = ["touch_list", "open_page"]
    actions_detail = ["touch_detail", "remove_detail"]
    actions_row = ["touch_detail"]
    actions_hidden = ["touch_hidden"]

    @action(description="Touch all")
    def touch_list(self, request):
        CALLS.append("list")
        return HttpResponse("done")

    @shows_own_page
    @action(description="Open page")
    def open_page(self, request):
        CALLS.append("page")
        return HttpResponse("page")

    @action(description="Touch one", permissions=["change"])
    def touch_detail(self, request, object_id):
        CALLS.append(f"detail:{object_id}")
        return HttpResponse("done")

    @action(description="Remove one", variant=ActionVariant.DANGER)
    def remove_detail(self, request, object_id):
        CALLS.append(f"remove:{object_id}")
        return HttpResponse("done")

    @action(description="Touch hidden", url_path="touch-hidden")
    def touch_hidden(self, request, object_id):
        CALLS.append(f"hidden:{object_id}")
        return HttpResponse("done")


test_site = UnfoldAdminSite(name="post_actions_test")
test_site.register(Group, GroupActionsAdmin)


class MembersWithCopyPasteInline(SuperAppTabularInline):
    model = get_user_model().groups.through
    extra = 0
    display_copy_action = True
    display_paste_action = True


class MembersInline(SuperAppTabularInline):
    model = get_user_model().groups.through
    extra = 0


class GroupWithCopyPasteAdmin(SuperAppModelAdmin):
    inlines = [MembersWithCopyPasteInline]


class GroupWithPlainInlineAdmin(SuperAppModelAdmin):
    inlines = [MembersInline]


inline_site = UnfoldAdminSite(name="inline_copy_paste_test")
inline_site.register(Group, GroupWithCopyPasteAdmin)
plain_inline_site = UnfoldAdminSite(name="plain_inline_test")
plain_inline_site.register(Group, GroupWithPlainInlineAdmin)


class AuditedGroupAdmin(SuperAppModelAdmin):
    actions = ["rename_all"]
    actions_detail = ["touch_one", "refuse_one", "break_one"]
    actions_list = ["open_report"]

    @admin.action(description="Rename all")
    def rename_all(self, request, queryset):
        CALLS.append("rename_all")

    @action(description="Touch one")
    def touch_one(self, request, object_id):
        CALLS.append(f"touch:{object_id}")
        return HttpResponse("done")

    @action(description="Refuse one")
    def refuse_one(self, request, object_id):
        raise PermissionDenied

    @action(description="Break one")
    def break_one(self, request, object_id):
        raise RuntimeError("broken")

    @shows_own_page
    @action(description="Open report")
    def open_report(self, request):
        return HttpResponse("report")


audit_site = UnfoldAdminSite(name="audit_test")
audit_site.register(Group, AuditedGroupAdmin)


class GroupSearchAdmin(SuperAppModelAdmin):
    """List actions as the palette sees them: one that changes something, one that only opens a page, one that
    needs a permission nobody but superusers holds."""

    post_only_actions = False
    actions_list = ["recount_members", "open_report", "purge_all"]

    @action(description="Recount members")
    def recount_members(self, request):
        CALLS.append("recount")
        return HttpResponse("done")

    @shows_own_page
    @action(description="Open report")
    def open_report(self, request):
        return HttpResponse("report")

    @action(description="Purge all", permissions=["auth.delete_group"])
    def purge_all(self, request):
        CALLS.append("purge")
        return HttpResponse("done")


search_site = UnfoldAdminSite(name="search_test")
search_site.register(Group, GroupSearchAdmin)


class ThemedGroupAdmin(SuperAppModelAdmin):
    """The admin theme's list, record page and add dialog, as every admin gets them."""

    search_fields = ["name"]


class HorizontalFilterGroupAdmin(SuperAppModelAdmin):
    """An admin on Unfold's own list (horizontal filters), drawn without eval like every other page."""

    ui_list = False
    list_filter = ("name",)
    list_filter_options = {"name": {"horizontal": True}}


class ColumnsGroupAdmin(SuperAppModelAdmin):
    """A list with a column chooser (ui/columns.py): one column hidden until the person chooses."""

    list_display = ("name", "id", "member_count", "permission_count")
    default_hidden_columns = ("permission_count",)

    @display(description="Members")
    def member_count(self, obj):
        return obj.user_set.count()

    @display(description="Permissions")
    def permission_count(self, obj):
        return obj.permissions.count()


class UnfoldListColumnsGroupAdmin(ColumnsGroupAdmin):
    """Unfold's own list (ui_list = False), with the chooser next to its search."""

    ui_list = False


theme_site = UnfoldAdminSite(name="theme_test")
theme_site.register(Group, ThemedGroupAdmin)
eval_site = UnfoldAdminSite(name="eval_test")
eval_site.register(Group, HorizontalFilterGroupAdmin)
columns_site = UnfoldAdminSite(name="columns_test")
columns_site.register(Group, ColumnsGroupAdmin)
unfold_columns_site = UnfoldAdminSite(name="unfold_columns_test")
unfold_columns_site.register(Group, UnfoldListColumnsGroupAdmin)


class ExchangeGroupResource(resources.ModelResource):
    """Groups by ID and name; a row without a name is a problem of that row (the model's own checks)."""

    class Meta:
        model = Group
        fields = ("id", "name")
        clean_model_instances = True


class ExchangeGroupAdmin(SuperAppModelAdmin):
    """Import and export in the theme's dialogs (ui/data_exchange.py)."""

    resource_classes = [ExchangeGroupResource]
    list_display = ("name", "id")
    search_fields = ["name"]


class RefusingExchangeGroupAdmin(ExchangeGroupAdmin):
    """An admin that takes no import for a reason of its own."""

    def get_import_refusal(self, request):
        return "Groups come from the directory sync."


class UnfoldListExchangeGroupAdmin(ExchangeGroupAdmin):
    """Unfold's own list: django-import-export's own pages."""

    ui_list = False


exchange_site = UnfoldAdminSite(name="exchange_test")
exchange_site.register(Group, ExchangeGroupAdmin)
refusing_exchange_site = UnfoldAdminSite(name="refusing_exchange_test")
refusing_exchange_site.register(Group, RefusingExchangeGroupAdmin)
unfold_exchange_site = UnfoldAdminSite(name="unfold_exchange_test")
unfold_exchange_site.register(Group, UnfoldListExchangeGroupAdmin)

urlpatterns = [
    path("exchange-test/", exchange_site.urls),
    path("refusing-exchange-test/", refusing_exchange_site.urls),
    path("unfold-exchange-test/", unfold_exchange_site.urls),
    path("theme-test/", theme_site.urls),
    path("eval-test/", eval_site.urls),
    path("columns-test/", columns_site.urls),
    path("unfold-columns-test/", unfold_columns_site.urls),
    path("search-test/", search_site.urls),
    path("post-actions-test/", test_site.urls),
    path("inline-copy-paste-test/", inline_site.urls),
    path("plain-inline-test/", plain_inline_site.urls),
    path("audit-test/", audit_site.urls),
    *project_urlpatterns,
]
