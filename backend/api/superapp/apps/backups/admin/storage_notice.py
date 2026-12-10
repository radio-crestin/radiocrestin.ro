import logging

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.utils.html import format_html

from superapp.apps.backups.storage import STORAGE_NOT_CONFIGURED_MESSAGE, is_backup_storage_configured

logger = logging.getLogger(__name__)


def file_download_link(file):
    """
    The archive's name, linked to a signed download URL when the backup storage is configured.

    Without a bucket there is nothing to sign: reading file.url raised and the whole page answered 500.
    """
    if not file:
        return "-"
    if not is_backup_storage_configured(file.storage):
        return file.name
    try:
        url = file.url
    except Exception:
        logger.exception(f"Could not build the download URL of {file.name}")
        return file.name
    return format_html('<a href="{}">{}</a>', url, file.name)


class BackupStorageAdminMixin:
    """
    Backup and Restore admin without configured backup storage: a notice on the list and detail pages, and add
    forms that refuse to save (the archive could neither be written nor read).
    """

    def warn_if_storage_missing(self, request):
        if not is_backup_storage_configured():
            messages.warning(request, STORAGE_NOT_CONFIGURED_MESSAGE)
            return True
        return False

    def changelist_view(self, request, extra_context=None):
        # GET only: actions post to the list and redirect back to it, which would show the notice twice.
        if request.method == "GET":
            self.warn_if_storage_missing(request)
        return super().changelist_view(request, extra_context)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method == "GET":
            self.warn_if_storage_missing(request)
        return super().changeform_view(request, object_id, form_url, extra_context)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if obj is not None or is_backup_storage_configured():
            return form

        class StorageRequiredForm(form):
            def clean(self):
                super().clean()
                raise ValidationError(STORAGE_NOT_CONFIGURED_MESSAGE)

        return StorageRequiredForm
