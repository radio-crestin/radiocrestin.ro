"""Reviews: listeners' stars (and a message) for a station or one of its songs. The list answers what people say
(with a message), the low ratings to look at, and the unverified ones; a review links to its station, song and
listener."""
from django.contrib import admin
from django.db.models import Q
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.contrib.filters.admin import AutocompleteSelectFilter
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.pages import DetailRow, QuickFilter

from ..models import Reviews

MAX_STARS = 5
VERIFIED_LABELS = {True: 'success', False: ''}


def stars_text(stars):
    """★★★☆☆ and the number, for people and for screen readers ("3 of 5")."""
    if stars is None:
        return '-'
    return format_html('<span aria-hidden="true">{}{}</span> <span class="text-text-3">{}</span>',
                       '★' * stars, '☆' * (MAX_STARS - stars),
                       _('%(stars)s of %(max)s') % {'stars': stars, 'max': MAX_STARS})


@admin.register(Reviews, site=superapp_admin_site)
class ReviewsAdmin(SuperAppModelAdmin):
    list_display = ['stars_display', 'message_preview', 'verified_status', 'station', 'song', 'user_identifier',
                    'created_at', 'ip_address']
    default_hidden_columns = ('ip_address',)
    list_filter = [
        'stars',
        'verified',
        'created_at',
        ('station', AutocompleteSelectFilter),
        ('song', AutocompleteSelectFilter),
    ]
    list_select_related = ['station', 'song__artist']
    search_fields = ['ip_address', 'user_identifier', 'station__title', 'message', 'user__email',
                     'user__anonymous_id', 'song__name']
    autocomplete_fields = ['user', 'station', 'song']
    readonly_fields = ['created_at', 'updated_at', 'stars_display', 'ip_address']
    ordering = ['-created_at']
    actions = ['verify_reviews', 'unverify_reviews']
    fieldsets = (
        (_('Review'), {'fields': ('station', 'song', 'stars', 'message')}),
        (_('Reviewer'), {'fields': ('ip_address', 'user_identifier', 'user')}),
        (_('Status'), {'fields': ('verified',)}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('ui-form-only', 'collapse')}),
    )
    ui_status_column = 'verified_status'
    ui_quick_filters = (
        QuickFilter('with-message', _('With a message'), q=Q(message__isnull=False) & ~Q(message='')),
        QuickFilter('low', _('1–2 stars'), q=Q(stars__lte=2)),
        QuickFilter('high', _('4–5 stars'), q=Q(stars__gte=4)),
        QuickFilter('unverified', _('Unverified'), q=Q(verified=False), more=True),
    )
    ui_empty_text = _('Reviews appear here when listeners rate a station or a song.')

    def has_add_permission(self, request):
        return False  # listeners write reviews from the apps and the website: staff never make one up

    def get_ui_search_placeholder(self, request):
        return _('Search by message, station or song')

    @display(description=_('Rating'), ordering='stars')
    def stars_display(self, obj):
        return stars_text(obj.stars)

    @display(description=_('Message'))
    def message_preview(self, obj):
        if not obj.message:
            return format_html('<span class="text-text-3">{}</span>', _('No message'))
        return obj.message[:100] + '…' if len(obj.message) > 100 else obj.message

    @display(description=_('Status'), ordering='verified', label=VERIFIED_LABELS)
    def verified_status(self, obj):
        return obj.verified, _('Verified') if obj.verified else _('Unverified')

    # ------------------------------------------------------------ record page

    def get_ui_detail_title(self, request, obj):
        return _('%(stars)s-star review of %(station)s') % {'stars': obj.stars, 'station': obj.station.title}

    def get_ui_detail_facts(self, request, obj):
        facts = [DetailRow(_('Rating'), stars_text(obj.stars))]
        if obj.song_id:
            url = reverse('admin:radio_crestin_songs_change', args=(obj.song_id,))
            facts.append(DetailRow(_('Song'), format_html('<a class="el-link" href="{}">{}</a>', url, obj.song)))
        if obj.user_id:
            url = reverse('admin:radio_crestin_appusers_change', args=(obj.user_id,))
            facts.append(DetailRow(_('Listener'), format_html('<a class="el-link" href="{}">{}</a>', url,
                                                              obj.user.email or obj.user.anonymous_id)))
        return facts

    @admin.action(description=_('Verify selected reviews'))
    def verify_reviews(self, request, queryset):
        updated = queryset.update(verified=True)
        self.message_user(request, _('%(count)s reviews verified.') % {'count': updated})

    @admin.action(description=_('Unverify selected reviews'))
    def unverify_reviews(self, request, queryset):
        updated = queryset.update(verified=False)
        self.message_user(request, _('%(count)s reviews unverified.') % {'count': updated})
