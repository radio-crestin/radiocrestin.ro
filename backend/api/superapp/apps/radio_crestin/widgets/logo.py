"""The logo: pick a picture, frame it in the square (move, zoom, turn, the corners' colour) and send it as a
1024 × 1024 PNG. The website's update page has the same editor (web/.../Agreement/ArtworkField.tsx, ArtworkEditor.tsx).

The browser only frames the picture: the server decodes the file and saves it again (agreement_artwork.clean_upload),
whatever sent it. Without JavaScript the widget is a plain file input, and the server crops the picture square.
"""
from django import forms
from django.core.exceptions import ValidationError
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _

from ..services import agreement_artwork
from .media import WIDGET_MEDIA, with_class

ACCEPT = 'image/png,image/jpeg,image/webp'
# The browser's own check before it opens a file: the editor sends a smaller PNG, so the original may be larger than
# what the server takes (agreement_artwork.MAX_UPLOAD_BYTES).
BROWSER_MAX_BYTES = 20 * 1024 * 1024
MB = 1024 * 1024

COPY = {
    'station': {
        'rule': _('Pătrată, de cel puțin 512 pixeli.'),
        'pending': _('Am primit sigla nouă. O verificăm înainte să o afișăm.'),
        'new': _('Sigla nouă se trimite odată cu formularul.'),
        'change': _('Schimbați sigla'),
        'choose': _('Alegeți sigla'),
        'discard_label': _('Renunțați la sigla nouă'),
        'view': _('Vedeți sau încadrați sigla'),
        'editor_title': _('Încadrați sigla'),
        'editor_title_named': _('Sigla stației {name}'),
        'icon': 'wave',
    },
    'producer': {
        'rule': _('Pătrată, de cel puțin 512 pixeli.'),
        'pending': _('Am primit imaginea nouă. O verificăm înainte să o afișăm.'),
        'new': _('Imaginea nouă se trimite odată cu formularul.'),
        'change': _('Schimbați imaginea'),
        'choose': _('Alegeți imaginea'),
        'discard_label': _('Renunțați la imaginea nouă'),
        'view': _('Vedeți sau încadrați imaginea'),
        'editor_title': _('Încadrați imaginea'),
        'editor_title_named': _('Imaginea pentru {name}'),
        'icon': 'disc',
    },
}
EDITOR_COPY = {
    'discard': _('Renunțați'),
    'hint': _('Mutați imaginea în pătrat pentru a o încadra. În aplicații, colțurile siglei sunt rotunjite.'),
    'opening': _('Se pregătește imaginea…'),
    'open_failed': _('Nu am putut deschide imaginea. Încercați alt fișier.'),
    'canvas_label': _('Previzualizare. Mutați imaginea cu mouse-ul sau cu săgețile; măriți cu + și −.'),
    'zoom': _('Mărire'),
    'rotate': _('Rotire'),
    'background': _('Fundal'),
    'backgrounds': (('transparent', _('Transparent')), ('white', _('Alb')), ('black', _('Negru'))),
    'close': _('Închideți'),
    'cancel': _('Anulați'),
    'use': _('Folosiți imaginea'),
    # What the browser finds before the server sees the file.
    'not_image': _('Alegeți o imagine în format PNG, JPG sau WebP.'),
    'too_large': format_lazy(_('Imaginea depășește {mb} MB. Alegeți un fișier mai mic.'), mb=BROWSER_MAX_BYTES // MB),
}
# The server's answers (agreement_artwork.ArtworkError codes).
ERRORS = {
    'invalid_image': _('Alegeți o imagine în format PNG, JPG sau WebP.'),
    'too_small': format_lazy(_('Alegeți o imagine de cel puțin {side} × {side} pixeli.'),
                             side=agreement_artwork.MIN_SIDE),
    'too_large': format_lazy(_('Imaginea depășește {mb} MB. Alegeți un fișier mai mic.'),
                             mb=agreement_artwork.MAX_UPLOAD_BYTES // MB),
}


def _own(url):
    """`url` when it is this site's (a path: the canvas may read it), else ""."""
    return url if url.startswith('/') and not url.startswith('//') else ''


class LogoInput(forms.FileInput):
    """The logo's row (its picture, what will happen to it, "Schimbați sigla") and the editor's dialog.

    `show()` gives it the pictures to draw; the form's field posts `<name>` (the framed PNG) and, when the person drops
    the logo still waiting for review, `<name>-discard=1`.
    """

    template_name = 'radio_crestin/widgets/logo.html'
    media = WIDGET_MEDIA

    def __init__(self, attrs=None, kind='station'):
        super().__init__(with_class({'accept': ACCEPT, **(attrs or {})}, 'rc-logo-file'))
        self.kind = kind
        self.subject = ''
        self.current_url = ''
        self.pending_url = ''
        self.current_source = ''
        self.pending_source = ''

    def show(self, *, subject='', current_url='', pending_url='', current_source='', pending_source=''):
        """What the row shows. `subject`: the station's or artist's name, for the editor's title. `current_url`: the
        logo the apps show now; `pending_url`: a new one sent before and waiting for review (empty: none).
        `*_source`: the same picture from this site or sent with CORS, for the editor's canvas (default: the shown URL
        when it is this site's, a path). Without one, the picture can be replaced, not framed again: a click on it
        chooses a file."""
        self.subject = subject or ''
        self.current_url = current_url or ''
        self.pending_url = pending_url or ''
        self.current_source = current_source or _own(self.current_url)
        self.pending_source = pending_source or _own(self.pending_url)

    @staticmethod
    def discard_name(name):
        return f'{name}-discard'

    def value_from_datadict(self, data, files, name):
        upload = files.get(name)
        if upload:
            return upload
        return False if data.get(self.discard_name(name)) == '1' else None

    def value_omitted_from_data(self, data, files, name):
        return name not in files and self.discard_name(name) not in data

    def use_required_attribute(self, initial):
        # The editor fills the file input itself, and a logo shown already counts: the server checks.
        return False

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context['widget']
        copy = COPY[self.kind]
        discarded = value is False
        pending = self.pending_url and not discarded
        title = copy['editor_title_named'].format(name=self.subject) if self.subject else copy['editor_title']
        widget.update(
            copy={**EDITOR_COPY, **copy, 'editor_title': title, 'too_small': ERRORS['too_small']},
            discard_name=self.discard_name(name),
            discarded=discarded,
            current_url=self.current_url,
            pending_url=self.pending_url,
            current_source=self.current_source,
            pending_source=self.pending_source,
            shown_url=self.pending_url if pending else self.current_url,
            status=copy['pending'] if pending else copy['rule'],
            side=agreement_artwork.SIDE,
            min_side=agreement_artwork.MIN_SIDE,
            max_bytes=BROWSER_MAX_BYTES,
        )
        return context


class LogoField(forms.FileField):
    """A new logo: cleans to a ContentFile (a square PNG of at most 1024 px, decoded and saved again by Pillow), to
    None when nothing was sent, or to False when the person dropped the pending logo (`<name>-discard`)."""

    widget = LogoInput

    def __init__(self, *, kind='station', **kwargs):
        kwargs.setdefault('widget', LogoInput(kind=kind))
        super().__init__(**kwargs)

    def bound_data(self, data, initial):
        # A form back with errors keeps the pending logo dropped (a chosen file can't come back).
        return False if data is False else super().bound_data(data, initial)

    def to_python(self, data):
        if data in self.empty_values:
            return None
        try:
            return agreement_artwork.clean_upload(data)
        except agreement_artwork.ArtworkError as error:
            raise ValidationError(ERRORS[error.code], code=error.code) from error
