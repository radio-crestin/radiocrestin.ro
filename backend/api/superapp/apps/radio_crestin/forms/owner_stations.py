"""Which stations an owner has, edited on the agreement's page and on the owner's page: the theme's searchable selector
(type to find a station, tick to add it, untick to remove it), saved with the page or from its pencil's form.

A station ticked here that belongs to another owner moves here (its option names that owner); a station unticked is
left without an owner. What a move does to what hung on the old owner: services/station_owners.py `moved`."""
from django import forms
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext, gettext_lazy as _

from ..models import StationOwner, Stations
from ..widgets.owner_stations import OwnerStationsWidget

FIELD = 'owner_stations'
HELP = _("Type to find a station; tick it to add it, untick it to remove it. A station of another owner moves here: "
         "that owner's login no longer sees it, and this owner checks it in My stations. A station removed is left "
         "without an owner.")


class OwnerStationsField(forms.ModelMultipleChoiceField):
    """Every station, named with its owner when that's another one (it would move) and when it's disabled."""

    owner: StationOwner | None = None

    def __init__(self, **kwargs):
        super().__init__(Stations.objects.select_related('owner').order_by('title'), required=False,
                         widget=OwnerStationsWidget(), label=_('Stations'), help_text=HELP, **kwargs)

    def label_from_instance(self, station):
        notes = []
        if station.owner_id and (self.owner is None or station.owner_id != self.owner.pk):
            notes.append(gettext('now: %(owner)s') % {'owner': station.owner})
        if station.disabled:
            notes.append(gettext('disabled'))
        return f"{station.title} ({', '.join(notes)})" if notes else station.title

    def ui_read(self, value):
        """The record page (the theme's read mode): the owner's stations as links, as before."""
        stations = list(self.owner.stations.order_by('station_order', 'title')) if self.owner else []
        return format_html_join(', ', '<a class="el-link" href="{}">{}</a>', (
            (reverse('admin:radio_crestin_stations_change', args=(station.pk,)), station.title) for station in stations
        )) or format_html('<span class="el-muted">{}</span>', '-')


def bind(form: forms.ModelForm, owner: StationOwner | None):
    """Points the form's field at `owner` (its stations ticked), or takes it out when there is none yet."""
    if FIELD not in form.fields:
        return
    if owner is None or owner.pk is None:
        del form.fields[FIELD]
        return
    field = form.fields[FIELD]
    field.owner = owner
    form.initial.setdefault(FIELD, list(owner.stations.values_list('pk', flat=True)))


def save(form: forms.ModelForm, owner: StationOwner | None):
    """Moves the stations as the form says, when it changed them."""
    from ..services import station_owners

    if owner is not None and FIELD in form.fields and FIELD in form.changed_data:
        return station_owners.set_stations(owner, form.cleaned_data[FIELD])
    return [], []


def can_move(request) -> bool:
    """Moving a station changes the station: only for who may change stations."""
    return request.user.has_perm('radio_crestin.change_stations')


def save_and_say(request, form: forms.ModelForm, owner: StationOwner | None):
    """`save`, and what moved in a message ("Added: Radio Unu (from Radio Doi). Removed: Radio Trei.")."""
    from django.contrib import messages

    added, removed = save(form, owner)
    if added or removed:
        messages.info(request, moved_words(added, removed))


def moved_words(added, removed) -> str:
    parts = []
    if added:
        parts.append(gettext('Added: %(stations)s.') % {'stations': ', '.join(station.title for station in added)})
    if removed:
        parts.append(gettext('Removed (now without an owner): %(stations)s.') % {
            'stations': ', '.join(station.title for station in removed)})
    return ' '.join(parts)


def only_if_shown(form_class, fields):
    """Takes the field out of an admin form that doesn't show it (adding, a producer's, one fieldset's dialog, who
    may not move stations): a declared field is in every form, and posted without it would leave the owner none."""
    if FIELD not in (fields or ()):
        form_class.base_fields.pop(FIELD, None)
    return form_class
