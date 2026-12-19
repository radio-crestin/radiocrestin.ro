"""The TV apps' verse of the day: give a verse a date to show it that day; disable one to skip it. The dated verses
are the WhatsApp groups' (resursecrestine.ro), fetched every night at 01:00; the newest come first. The list shows
what is coming (dated from today on), the verses without a date and the disabled ones; date and on/off stay
editable in the list."""
from django.contrib import admin
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import DailyVerse
from ..services.background_images import sized_url
from .picture_cells import picture, picture_name


def upcoming_q():
    return Q(date__gte=timezone.localdate(), enabled=True)


@admin.register(DailyVerse, site=superapp_admin_site)
class DailyVerseAdmin(SuperAppModelAdmin):
    list_display = ['verse_cell', 'text_preview', 'translation', 'date', 'enabled', 'updated_at']
    default_hidden_columns = ('updated_at',)
    ui_primary_column = 'text_preview'  # the verse's text takes the width, not its reference
    list_editable = ['date', 'enabled']
    list_filter = ['enabled', ('date', admin.EmptyFieldListFilter), 'translation']
    search_fields = ['reference', 'text']
    ordering = [F('date').desc(nulls_last=True), 'id']  # the newest dated verses first
    readonly_fields = ['large_preview', 'image_copy_url', 'created_at', 'updated_at']
    fieldsets = (
        (_('Verse'), {'fields': ('reference', 'text', 'translation')}),
        (_('Where in the Bible'), {'fields': ('book', 'chapter', 'verse_start', 'verse_end'), 'classes': ('collapse',)}),
        (_('When'), {'fields': ('date', 'enabled')}),
        (_('Picture'), {'fields': ('image_url', 'image_copy_url', 'large_preview')}),
        (_('Source'), {'fields': ('source_url',)}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_quick_filters = (
        QuickFilter('upcoming', _('Upcoming'), q=upcoming_q),
        QuickFilter('undated', _('Without a date'), q=Q(date__isnull=True)),
        QuickFilter('disabled', _('Disabled'), q=Q(enabled=False), more=True),
    )
    ui_empty_text = _('A verse with a date shows on the TV apps that day.')

    def get_ui_search_placeholder(self, request):
        return _('Search by reference or text')

    @display(description=_('Reference'), ordering='reference')
    def verse_cell(self, obj):
        return picture_name(sized_url(obj.image_url, 96) if obj.image_url else '', obj.reference, placeholder='book')

    @display(description=_('Text'))
    def text_preview(self, obj):
        return obj.text  # whole: the table's primary column wraps it to 2 lines, the rest in the cell's title

    @display(description=_('Picture'))
    def large_preview(self, obj):
        return picture(sized_url(obj.image_url, 960)) if obj and obj.image_url else ''
    large_preview.ui_wide = True

    def get_ui_detail_title(self, request, obj):
        return obj.reference

    def get_ui_detail_facts(self, request, obj):
        return [
            DetailRow(_('Shows on'), obj.date or _('No date')),
            DetailRow(_('Enabled'), _('Yes') if obj.enabled else _('No')),
        ]
