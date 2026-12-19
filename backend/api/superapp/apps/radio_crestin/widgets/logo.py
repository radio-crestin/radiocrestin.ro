"""The logo: pick a picture, frame it in the square (move, zoom, turn, the corners' colour) and send it as a
1024 × 1024 PNG. The website's update page has the same editor (web/.../Agreement/ArtworkField.tsx, ArtworkEditor.tsx).

The browser only frames the picture: the server decodes the file and saves it again (agreement_artwork.clean_upload),
whatever sent it. Without JavaScript the widget is a plain file input, and the server crops the picture square.
"""
from django import forms
from django.core.exceptions import ValidationError
from django.utils.text import format_lazy
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from ..services import agreement_artwork
from .media import WIDGET_MEDIA, with_class

ACCEPT = 'image/png,image/jpeg,image/webp'
# The browser's own check before it opens a file: the editor sends a smaller PNG, so the original may be larger than
# what the server takes (agreement_artwork.MAX_UPLOAD_BYTES).
BROWSER_MAX_BYTES = 20 * 1024 * 1024
MB = 1024 * 1024

COPY = {
    'station': {
        'rule': _('Square, at least 512 pixels.'),
        'pending': _("We’ve received your new logo and will review it before publishing it."),
        'new': _('The new logo is sent with the form.'),
        'change': _('Change the logo'),
        'choose': _('Choose the logo'),
        'discard_label': _('Discard the new logo'),
        'view': _('View or frame the logo'),
        'editor_title': _('Frame the logo'),
        'editor_title_named': _('Logo of {name}'),
        'icon': 'wave',
    },
    'producer': {
        'rule': _('Square, at least 512 pixels.'),
        'pending': _("We’ve received your new picture and will review it before publishing it."),
        'new': _('The new picture is sent with the form.'),
        'change': _('Change the picture'),
        'choose': _('Choose the picture'),
        'discard_label': _('Discard the new picture'),
        'view': _('View or frame the picture'),
        'editor_title': _('Frame the picture'),
        'editor_title_named': _('Picture for {name}'),
        'icon': 'disc',
    },
}
EDITOR_COPY = {
    'discard': _('Discard'),
    'hint': _("Move the picture in the square to frame it. In the apps, the logo's corners are rounded."),
    'opening': _('Preparing the picture…'),
    'open_failed': _("We couldn't open the picture. Try another file."),
    'canvas_label': _('Preview. Move the picture with the mouse or the arrow keys; zoom with + and −.'),
    'zoom': _('Zoom'),
    'rotate': pgettext_lazy('picture', 'Rotate'),
    'background': _('Background'),
    'backgrounds': (('transparent', _('Transparent')), ('white', _('White')), ('black', _('Black'))),
    'close': _('Close'),
    'cancel': _('Cancel'),
    'use': _('Use the picture'),
    # What the browser finds before the server sees the file.
    'not_image': _('Choose a PNG, JPG or WebP image.'),
    'too_large': format_lazy(_('The image is over {mb} MB. Choose a smaller file.'), mb=BROWSER_MAX_BYTES // MB),
}
# The server's answers (agreement_artwork.ArtworkError codes).
ERRORS = {
    'invalid_image': _('Choose a PNG, JPG or WebP image.'),
    'too_small': format_lazy(_('Choose an image of at least {side} × {side} pixels.'),
                             side=agreement_artwork.MIN_SIDE),
    'too_large': format_lazy(_('The image is over {mb} MB. Choose a smaller file.'),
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
    skeleton_px = (66, 118)  # its row while a dialog's form loads (admin_portal containers.field_height); stacked on a phone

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
