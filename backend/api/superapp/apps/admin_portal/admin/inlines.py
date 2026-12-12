"""Inlines with the cached relation selects and ``rich_text_fields`` (admin/rich_text.py); the tabular one adds CSV
copy and paste."""

from unfold.admin import StackedInline, TabularInline

from ..autocomplete import CachedAutocompleteForeignKeyMixins
from .rich_text import RichTextFieldsMixin


class SuperAppTabularInline(RichTextFieldsMixin, CachedAutocompleteForeignKeyMixins, TabularInline):
    # unfold's tabular inline (included unchanged) plus the CSV copy/paste buttons of inlines that set
    # display_copy_action / display_paste_action. Copy puts the rows on the clipboard as tab-separated text with a
    # heading row; paste fills the rows already there, matched by their read-only cells (else their first column),
    # adds none and saves nothing until the form does. With either set, the theme's edit form keeps this template
    # for the inline and opens as a page, where its script runs (ui/containers.py own_template).
    template = "admin_portal/edit_inline/tabular.html"

    class Media:
        # After Django's jQuery and jquery.init.js (it uses django.jQuery): Media keeps this order when it merges.
        js = (
            "admin/js/vendor/jquery/jquery.js",
            "admin/js/jquery.init.js",
            "admin_portal/js/tabular_inline_import_export.js",
        )


class SuperAppStackedInline(RichTextFieldsMixin, CachedAutocompleteForeignKeyMixins, StackedInline):
    pass
