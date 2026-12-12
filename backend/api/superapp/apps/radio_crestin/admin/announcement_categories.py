"""Announcement categories: the coloured tag on an announcement's card (Community, Event, ...), also a form's accent.
A tab of the Announcements section; a category's page lists the announcements and forms that use it."""
from django.contrib import admin
from django.db.models import Count
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from ..models import AnnouncementCategory
from .announcements import ANNOUNCEMENTS


@admin.register(AnnouncementCategory, site=superapp_admin_site)
class AnnouncementCategoryAdmin(SuperAppModelAdmin):
    list_display = ['tag_cell', 'slug', 'announcements_cell', 'ordering']
    list_editable = ['ordering']
    search_fields = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ['tag_preview', 'created_at', 'updated_at']
    fieldsets = (
        (_('Category'), {'fields': ('name', 'slug', 'color', 'tag_preview', 'ordering')}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_section = ANNOUNCEMENTS
    ui_empty_text = _('A category is the coloured tag on an announcement’s card.')
    ui_related = (
        ('announcements', {'columns': ('title_cell', 'state_badge', 'runs_cell'), 'title': _('Announcements')}),
        ('forms', {'columns': ('title', 'kind', 'submission_count'), 'title': _('Forms')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(announcement_total=Count('announcements'))

    @display(description=_('Name'), ordering='name')
    def tag_cell(self, obj):
        """The tag as the cards draw it: the colour (a swatch, as the theme draws colours) and the name."""
        if not obj.color:
            return obj.name
        return format_html('<span class="el-swatch" style="background:{}" aria-hidden="true"></span>{}',
                           obj.color, obj.name)

    @display(description=_('Announcements'), ordering='announcement_total')
    def announcements_cell(self, obj):
        return obj.announcement_total

    @display(description=_('Tag'))
    def tag_preview(self, obj):
        """The tag as a card shows it: its colour behind the name, in the text colour that contrasts most."""
        if not obj or not obj.color:
            return ''
        return format_html('<span class="el-pill" style="background:{};color:{}">{}</span>',
                           obj.color, obj.text_color, obj.name)
