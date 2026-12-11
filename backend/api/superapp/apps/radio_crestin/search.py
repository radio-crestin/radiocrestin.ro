"""The search palette (⌘K, Unfold's command search): records first ("Station · Aripi Spre Cer"), then what admin_portal
finds (pages, "New ...", list actions: ui/search.py). UNFOLD["COMMAND"]["search_callback"] names it (settings.py).

Each kind of record is looked up through its admin on this site, for whoever may view that admin, in that admin's
queryset: a partner's admins (partners.partner_admin) hold only the partner's rows, and staff admins are not a
partner's to view, so a partner finds only their own stations. At most LIMIT records of a kind, each lookup narrow:
a name (those starting with the words first, with or without Romanian diacritics: "crestin" finds "Creștin"), an
app user only by id or email.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Callable

from django.apps import apps
from django.db.models import Case, IntegerField, Q, QuerySet, Value, When
from django.urls import NoReverseMatch, reverse
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _
from unfold.dataclasses import SearchResult

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import search as admin_search

LIMIT = 5
SHORTEST = 2
# Songs and artists: thousands of names, with trigram indexes, which need three letters.
SHORTEST_IN_BIG_TABLES = 3
# The letters people type for Romanian ones (the old cedilla forms too); a regex of them still uses the trigram indexes.
ROMANIAN_LETTERS = {'a': 'aăâ', 'i': 'iî', 's': 'sșş', 't': 'tțţ'}


def loose(term: str) -> str:
    """A regex for `term` with or without Romanian diacritics: "crestin" → "cre[sșşSȘŞ][tțţTȚŢ][iîIÎ]n"."""
    folded = ''.join(c for c in unicodedata.normalize('NFKD', term) if not unicodedata.combining(c))
    return ''.join(
        f'[{ROMANIAN_LETTERS[c.lower()]}{ROMANIAN_LETTERS[c.lower()].upper()}]' if c.lower() in ROMANIAN_LETTERS
        else re.escape(c) for c in folded
    )


def by_name(field: str, *more: str, shortest: int = SHORTEST) -> Callable[[QuerySet, str], QuerySet | None]:
    """Rows whose `field` (or one of `more`) holds the words; those whose `field` starts with them first."""
    def match(queryset, term):
        if len(term) < shortest:
            return None
        pattern = loose(term)
        words = Q(**{f'{field}__iregex': pattern})
        for lookup in more:
            words |= Q(**{f'{lookup}__iregex': pattern})
        first = Case(When(**{f'{field}__iregex': f'^{pattern}'}, then=Value(0)), default=Value(1),
                     output_field=IntegerField())
        return queryset.filter(words).annotate(_starts=first).order_by('_starts', field, 'pk')
    return match


def by_id_or_email(queryset, term):
    """An app user by its id (all digits) or by email (words with an "@"): their emails have no index, so the
    newest are read first and a plain word doesn't scan them."""
    if term.isdigit():
        return queryset.filter(pk=int(term))
    if '@' in term:
        return queryset.filter(email__icontains=term).order_by('-pk')
    return None


@dataclass
class RecordResult(SearchResult):
    sub: str = ''  # the palette's line under the title (admin_portal's palette_list.html); `description` is the group


@dataclass(frozen=True)
class Kind:
    model: str  # app_label.ModelName
    label: Any  # "Station": a result reads "Station · <name>"
    match: Callable[[QuerySet, str], QuerySet | None]
    name: Callable[[Any], str]
    icon: str
    describe: Callable[[Any], str] | None = None  # the line under the title
    related: tuple[str, ...] = ()  # what `describe` reads


def _app_user(user):
    return user.email or user.anonymous_id or str(user.pk)


KINDS = (
    Kind('radio_crestin.Stations', _('Station'), by_name('title', 'slug'), lambda obj: obj.title, 'wave',
         describe=lambda obj: obj.slug),
    Kind('partners.PartnerStation', _('Station'), by_name('title'), lambda obj: obj.title, 'wave'),  # "My stations"
    Kind('radio_crestin.StationGroups', _('Station group'), by_name('name', 'slug'), lambda obj: obj.name, 'folder'),
    Kind('radio_crestin.StationOwner', _('Station owner'), by_name('name'), lambda obj: obj.name, 'building'),
    Kind('radio_crestin.Songs', _('Song'), by_name('name', shortest=SHORTEST_IN_BIG_TABLES), lambda obj: obj.name,
         'disc', describe=lambda obj: obj.artist.name if obj.artist_id else '', related=('artist',)),
    Kind('radio_crestin.Artists', _('Artist'), by_name('name', shortest=SHORTEST_IN_BIG_TABLES), lambda obj: obj.name,
         'user'),
    Kind('radio_crestin.AppUsers', _('App user'), by_id_or_email, _app_user, 'users'),
)


def _admin_for(label: str):
    try:
        return superapp_admin_site._registry.get(apps.get_model(label))
    except LookupError:
        return None


def _found(kind: Kind, model_admin, request, term: str) -> list[SearchResult]:
    found = kind.match(model_admin.get_queryset(request), term)
    if found is None:
        return []
    opts = model_admin.model._meta
    results = []
    for obj in found.select_related(*kind.related)[:LIMIT]:
        try:
            link = reverse(f'{superapp_admin_site.name}:{opts.app_label}_{opts.model_name}_change', args=[obj.pk])
        except NoReverseMatch:
            continue
        results.append(RecordResult(
            title=f'{kind.label} · {kind.name(obj) or obj.pk}', description=capfirst(str(opts.verbose_name_plural)),
            link=link, icon=kind.icon, sub=kind.describe(obj) if kind.describe else '',
        ))
    return results


def records(request, term: str) -> list[SearchResult]:
    """The records matching `term` that this person may open, LIMIT of each kind."""
    results = []
    for kind in KINDS:
        model_admin = _admin_for(kind.model)
        if model_admin is not None and model_admin.has_module_permission(request) \
                and model_admin.has_view_permission(request):
            results += _found(kind, model_admin, request, term)
    return results


def search_callback(request, search_term: str) -> list[SearchResult]:
    """Records, then admin_portal's pages, "New ..." and actions."""
    term = (search_term or '').strip()
    user = getattr(request, 'user', None)
    if not term or user is None or not user.is_active or not user.is_staff:
        return []
    return records(request, term) + admin_search.search_callback(request, search_term)
