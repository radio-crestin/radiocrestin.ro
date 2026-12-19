from django.contrib import admin, messages
from django.utils.translation import gettext_lazy as _, ngettext

from ..models import OnDemand
from ..services import on_demand


class OnDemandActionsMixin:
    """Approve, refuse or clear music on demand from a list, for channels, artists and songs.
    Each change brings the availability of the songs it touches up to date (services/on_demand.py)."""
    on_demand_actions = ['approve_on_demand', 'refuse_on_demand', 'clear_on_demand']

    def songs_of(self, queryset):
        raise NotImplementedError

    def _decide(self, request, queryset, value):
        # The selected rows without the list's annotations and ordering.
        chosen = queryset.model.objects.filter(pk__in=list(queryset.values_list('pk', flat=True)))
        decided = chosen.update(on_demand=value)
        changed = on_demand.upsert(self.songs_of(chosen))
        self.message_user(request, ngettext(
            "%(count)d decided; %(songs)d songs changed availability.",
            "%(count)d decided; %(songs)d songs changed availability.", decided,
        ) % {'count': decided, 'songs': changed}, messages.SUCCESS)

    @admin.action(description=_("Approve for music on demand"), permissions=['change'])
    def approve_on_demand(self, request, queryset):
        self._decide(request, queryset, OnDemand.APPROVED)

    @admin.action(description=_("Refuse music on demand"), permissions=['change'])
    def refuse_on_demand(self, request, queryset):
        self._decide(request, queryset, OnDemand.REFUSED)

    @admin.action(description=_("Clear the music on demand decision"), permissions=['change'])
    def clear_on_demand(self, request, queryset):
        self._decide(request, queryset, OnDemand.UNDECIDED)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if 'on_demand' in form.changed_data:
            on_demand.upsert(self.songs_of(type(obj).objects.filter(pk=obj.pk)))
