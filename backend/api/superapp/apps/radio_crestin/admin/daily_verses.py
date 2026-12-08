from django.contrib import admin
from django.db.models import F
from django.template.defaultfilters import truncatechars
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import DailyVerse
from ..services.background_images import sized_url


@admin.register(DailyVerse, site=superapp_admin_site)
class DailyVerseAdmin(SuperAppModelAdmin):
    """The TV apps' verse of the day: give a verse a date to show it that day; disable one to skip it.

    The dated verses are the WhatsApp groups' (resursecrestine.ro), fetched every night at 01:00; the newest
    come first.
    """

    list_display = ['reference', 'text_preview', 'translation', 'preview', 'date', 'enabled', 'updated_at']
    list_display_links = ['reference', 'text_preview']
    list_editable = ['date', 'enabled']
    list_filter = ['enabled', ('date', admin.EmptyFieldListFilter), 'translation']
    search_fields = ['reference', 'text']
    ordering = [F('date').desc(nulls_last=True), 'id']
    readonly_fields = ['large_preview', 'image_copy_url', 'created_at', 'updated_at']
    fields = [
        'reference', 'text', 'translation', 'date', 'book', 'chapter', 'verse_start', 'verse_end',
        'source_url', 'image_url', 'image_copy_url', 'large_preview', 'enabled', 'created_at', 'updated_at',
    ]

    @admin.display(description=_("Text"))
    def text_preview(self, obj):
        return truncatechars(obj.text, 90)

    @admin.display(description=_("Picture"))
    def preview(self, obj):
        if not obj.image_url:
            return '-'
        return format_html(
            '<img src="{}" style="width:120px;height:68px;object-fit:cover;border-radius:6px" alt="">',
            sized_url(obj.image_url, 240),
        )

    @admin.display(description=_("Picture"))
    def large_preview(self, obj):
        if not obj.image_url:
            return '-'
        return format_html(
            '<img src="{}" style="width:480px;max-width:100%;border-radius:8px" alt="">',
            sized_url(obj.image_url, 960),
        )
