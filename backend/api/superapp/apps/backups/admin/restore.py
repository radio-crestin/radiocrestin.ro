import unfold.decorators
from django.conf import settings
from django.contrib import admin, messages
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.backups.admin.storage_notice import BackupStorageAdminMixin, file_download_link
from superapp.apps.backups.models.restore import MULTI_TENANT_ENABLED, Restore
from superapp.apps.backups.storage import STORAGE_NOT_CONFIGURED_MESSAGE, is_backup_storage_configured
from superapp.apps.backups.tasks.restore import process_restore


@admin.register(Restore, site=superapp_admin_site)
class RestoreAdmin(BackupStorageAdminMixin, SuperAppModelAdmin):
    list_display = ["name", "created_at", "file_link", "backup", "done", "has_error"]
    list_filter = ["created_at", "done"]
    search_fields = ["name", "created_at", "file"]
    autocomplete_fields = ["backup"] + (["tenant"] if MULTI_TENANT_ENABLED else [])
    actions = []
    actions_detail = [
        "retry_restore",
    ]

    def has_export_permission(self, request):
        return False

    def has_import_permission(self, request):
        return False

    def get_fields(self, request, obj=None):
        """
        Only show certain fields when adding a new restore.
        Show all fields when editing an existing restore.
        """
        if obj is None:  # Adding a new object
            fields = ["name", "file", "backup", "type", "cleanup_existing_data"]
            if MULTI_TENANT_ENABLED:
                fields.insert(1, "tenant")
            return fields
        # Editing an existing object
        fields = [
            "name",
            "file_link",
            "backup",
            "done",
            "error",
            "started_at",
            "finished_at",
            "created_at",
            "updated_at",
        ]
        if MULTI_TENANT_ENABLED:
            fields.insert(1, "tenant")
        return fields

    def get_readonly_fields(self, request, obj=None):
        """
        Make all fields except specific ones readonly when editing an existing restore.
        """
        if obj is None:  # Adding a new object
            return []
        # Editing an existing object
        readonly_fields = [
            "name",
            "type",
            "file_link",
            "backup",
            "created_at",
            "updated_at",
            "done",
            "error",
            "started_at",
            "finished_at",
            "cleanup_existing_data",
        ]
        if MULTI_TENANT_ENABLED:
            readonly_fields.insert(1, "tenant")
        return readonly_fields

    @admin.display(boolean=True, description=_("Error"))
    def has_error(self, obj):
        return bool(obj.error)

    @admin.display(description=_("File"), ordering="file")
    def file_link(self, obj):
        return file_download_link(obj.file)

    @unfold.decorators.action(description=_("Retry Restore"))
    def retry_restore(self, request, object_id: int):
        """
        Detail action to retry the restore process synchronously and raise any errors directly.
        """
        if not is_backup_storage_configured():
            messages.error(request, STORAGE_NOT_CONFIGURED_MESSAGE)
            return redirect(reverse_lazy("admin:backups_restore_change", args=(object_id,)))
        try:
            restore = Restore.objects.get(pk=object_id)
            # Call the process_restore function directly (not as a Celery task)
            # This will execute synchronously and raise any exceptions directly
            process_restore.apply(args=[restore.pk])
            # The task stores failures on the record instead of raising
            restore.refresh_from_db()
            if restore.error:
                messages.error(
                    request, _("Restore '%(name)s' failed: %(error)s") % {"name": restore.name, "error": restore.error}
                )
            else:
                messages.success(request, _("Restore '%(name)s' was successfully processed.") % {"name": restore.name})
        except Exception as e:
            # Capture and display the error directly to the user
            messages.error(request, _("Error processing restore: %(error)s") % {"error": e})
            if settings.DEBUG:
                raise e

        return redirect(reverse_lazy("admin:backups_restore_change", args=(object_id,)))

    def save_model(self, request, obj, form, change):
        """
        Set a default name for the restore if one is not provided.
        Format: "Restore YYYY-MM-DD HH:MM:SS"
        """
        if not obj.name:  # If name is None or empty
            # Format the current datetime
            current_time = timezone.now().strftime("%Y-%m-%d %H:%M:%S")
            obj.name = f"Restore {current_time}"

        super().save_model(request, obj, form, change)
