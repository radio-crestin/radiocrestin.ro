"""A station's note for staff: the newest pinned one of its record notes (admin_portal ui/notes.py, `ui_notes`), where it
is seen first (the user: "also to add a note, for example i've disabled this stations because it's playing ai
generated music").

    The page's header   under the station's state: the note, who wrote it and when, and a pencil that opens the
                        theme's dialog with its text; a save there adds a new pinned note (the older ones stay in Recent
                        activity); "Add note" when it has none. The rail's yellow card would say it twice: the page
                        has none (StationsAdmin.ui_record_context), and a note added, pinned or deleted in Recent
                        activity updates this line too (`refreshes_header`).
    The Stations list   a mark after the station's name with the note as its tip, and a "Note" column to choose.

Staff only: a note is a record of its own, never a station's field, so the API, GraphQL, exports, the update emails and
the partners' pages (PartnerStationAdmin has no notes) can't carry it; the guard answers 403 to a partner here.
"""
from django import forms
from django.contrib.admin.utils import unquote
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db.models import CharField, OuterRef, Subquery
from django.db.models.functions import Cast
from django.http import Http404
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import format_html
from django.utils.text import Truncator
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.templatetags.ui import icon
from superapp.apps.admin_portal.ui import containers, record_views
from superapp.apps.admin_portal.ui.htmx import is_htmx
from superapp.apps.admin_portal.ui.notes import NOTE_MAX_LENGTH, Note, render_note

HEADER_NOTE = 'admin/radio_crestin/stations/header_note.html'
HEADER_CHARS = 240  # of the note in the header; Recent activity has all of it
TIP_CHARS = 160  # of the note in the list's tip
COLUMN_CHARS = 80  # of the note in the list's column
ANNOTATION = 'staff_note'


class StationNoteForm(forms.Form):
    body = forms.CharField(
        label=_("Note"), max_length=NOTE_MAX_LENGTH, strip=True, widget=forms.Textarea(attrs={'rows': 4}),
        help_text=_("Staff only: partners never see it. It shows under the station's name and in Recent activity."),
    )


def pinned(station):
    """The station's newest pinned note, or None."""
    return Note.objects.on(station).filter(pinned=True).select_related('author').first()


def with_pinned_note(queryset):
    """Each station with the text of its newest pinned note (`staff_note`, None without one): one subquery."""
    notes = Note.objects.filter(
        content_type=ContentType.objects.get_for_model(queryset.model, for_concrete_model=True),
        object_id=Cast(OuterRef('pk'), CharField()),
        pinned=True,
    ).order_by('-created', '-id')
    return queryset.annotate(**{ANNOTATION: Subquery(notes.values('body')[:1])})


def dialog_url(model_admin, station):
    return reverse(f'{model_admin.admin_site.name}:radio_crestin_stations_note', args=(station.pk,))


def header_html(model_admin, request, station, oob=False):
    """The header's note line (header_note.html): the note, who and when, its pencil; else "Add note" for staff who
    may write one; '' for anyone else without a note."""
    note = pinned(station)
    url = dialog_url(model_admin, station) if record_views.can_note(model_admin, request, station) else ''
    if note is None and not url:
        return ''
    return render_to_string(HEADER_NOTE, {
        'note': note,
        'text': render_note(Truncator(' '.join(note.body.split())).chars(HEADER_CHARS)) if note is not None else '',
        'url': url,
        'oob': oob,
    }, request=request)


def list_mark(station):
    """After the station's name in the list: a mark whose tip is its note; '' without one."""
    body = getattr(station, ANNOTATION, None)
    if not body:
        return ''
    text = Truncator(' '.join(body.split())).chars(TIP_CHARS)
    return format_html('<span class="inline-flex el-muted" data-tip="{}">{}<span class="sr-only">{}</span>'
                       '</span>',
                       text, icon('message', size=14), _("Note: %(note)s") % {'note': text})


def column_text(station):
    body = getattr(station, ANNOTATION, None)
    return Truncator(' '.join(body.split())).chars(COLUMN_CHARS) if body else None


def note_dialog(model_admin, request, object_id):
    """"Add note" / "Change note": the theme's dialog with the shown note's text; a save adds it as a new pinned note
    (unchanged text adds nothing), and the page shows it at once (record_views.saved_response)."""
    station = model_admin.get_object(request, unquote(object_id))
    if station is None:
        raise Http404
    if not record_views.can_note(model_admin, request, station):
        raise PermissionDenied
    shown = pinned(station)
    data = request.POST if request.method == 'POST' else None
    form = StationNoteForm(data, initial={'body': shown.body} if shown is not None else None)
    if data is not None and form.is_valid():
        body = form.cleaned_data['body']
        if shown is None or body != shown.body.strip():
            Note.objects.create(record=station, author=request.user, body=body, pinned=True)
        return record_views.saved_response(model_admin, request, station, toast=_("Note saved"))
    return record_views.dialog_response(request, {
        **model_admin.admin_site.each_context(request),
        'opts': model_admin.model._meta,
        'original': station,
        'title': _("Change note") if shown is not None else _("Add note"),
        'summary': _("A new note shows in its place; the earlier ones stay in Recent activity.")
        if shown is not None else '',
        'form': form,
        'url': request.path,
        'submit': _("Save note"),
        'cancel': reverse(f'{model_admin.admin_site.name}:radio_crestin_stations_change', args=(station.pk,)),
        'size': 'md',
    })


def refreshes_header(model_admin, view):
    """A Recent activity note view (record_views.note_add, note_pin, note_delete) whose answer also redraws the
    header's note line and keeps the rail's note card away (the header says it), out of band."""

    def wrapped(request, object_id, *args, **kwargs):
        response = view(model_admin, request, object_id, *args, **kwargs)
        if request.method != 'POST' or not is_htmx(request) or containers.container_of(request) or \
                response.status_code != 200:
            return response
        station = model_admin.get_object(request, unquote(object_id))
        if station is None:
            return response
        if hasattr(response, 'render'):
            response.render()
        line = header_html(model_admin, request, station, oob=True) or \
            '<span id="station-note" hx-swap-oob="true"></span>'
        response.content = response.content + (line + '<div id="ui-rail-note" hx-swap-oob="true"></div>').encode()
        return response

    return model_admin.admin_site.admin_view(wrapped)
