"""A station's live stream address: the browser checks it plays 3 s after the typing stops, and a button plays it
(the website's StreamField.tsx and streamTest.ts). The server keeps the rules the update page's API applies to
`stream_url` (services/agreements.py): at most 500 characters, http or https, https:// added when it has no scheme.
"""
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _

from ..services import agreements
from ..services.contact_form import clean_text
from .media import WIDGET_MEDIA, with_class

MAX_LENGTH = 500
CHECK_DELAY_MS = 3000
READY_TIMEOUT_MS = 10_000
HLS_SCRIPT = 'radio_crestin/vendor/hls/hls.min.js'

COPY = {
    'play': _('Listen to the live stream'),
    'stop': _('Stop'),
    'checking': _('Checking the address…'),
    'ok': _('The live stream works.'),
    'failed': _("We couldn't play the live stream. Check the address."),
    'insecure': _("The address starts with http:// and can't play in this page. We check it after you save the "
                  "details."),
    'loading': _('Loading the live stream…'),
    'playing': _('The live stream is playing.'),
}
ERRORS = {
    'invalid': _('Check the live stream address. Example: https://stream.radio-exemplu.ro/live'),
    'max_length': _('Write at most %(limit_value)d characters.'),
    'required': _('Fill in this field.'),
}


class StreamUrlInput(forms.TextInput):
    """The address, a play button beside it and the check's result under it (`<id>_status`).

    A text input with the URL keyboard, not type="url": people type "radio.ro/live" and the browser would refuse it
    before the server adds the scheme."""

    template_name = 'radio_crestin/widgets/stream_url.html'
    media = WIDGET_MEDIA

    def __init__(self, attrs=None):
        defaults = {'inputmode': 'url', 'autocomplete': 'off', 'spellcheck': 'false', 'autocapitalize': 'off',
                    'placeholder': 'https://stream.radio-exemplu.ro/live'}
        super().__init__(with_class({**defaults, **(attrs or {})}, 'el-input'))

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context['widget']
        status_id = f"{widget['attrs'].get('id') or name}_status"
        described = widget['attrs'].get('aria-describedby', '').split()
        widget['attrs']['aria-describedby'] = ' '.join(dict.fromkeys([*described, status_id]))
        widget.update(copy=COPY, status_id=status_id, hls_src=static(HLS_SCRIPT), delay=CHECK_DELAY_MS,
                      timeout=READY_TIMEOUT_MS)
        return context


class StreamUrlField(forms.CharField):
    """Cleans to the address as the update page's API keeps it ("" when empty and not required)."""

    widget = StreamUrlInput
    default_error_messages = ERRORS

    def __init__(self, **kwargs):
        kwargs.setdefault('max_length', MAX_LENGTH)
        super().__init__(**kwargs)

    def to_python(self, value):
        # Control characters out, spaces as one (agreements._read).
        return ' '.join(clean_text(super().to_python(value)).split())

    def run_validators(self, value):
        super().run_validators(value)  # too long first, as the API
        # The API's own check of an address (agreements._check 'url': http or https, a host, no spaces).
        if value and agreements._check('url', value):
            raise ValidationError(self.error_messages['invalid'], code='invalid')

    def clean(self, value):
        value = super().clean(value)
        return value if not value or '://' in value else f'https://{value}'


def stream_check_policy() -> dict:
    """The site's Content Security Policy plus what the in-page check needs, for the pages that render a
    StreamUrlField only: hls.js fetches an HLS playlist and its segments from the station's host (connect-src) and plays
    them through a MediaSource (blob: media). Every other page keeps the strict site-wide policy."""
    policy = {key: list(value) if isinstance(value, list | tuple) else value for key, value in settings.SECURE_CSP.items()}
    policy['connect-src'] = [*policy.get('connect-src', ["'self'"]), 'https:']
    policy['media-src'] = [*policy.get('media-src', ["'self'"]), 'https:', 'blob:']
    return policy


def allow_stream_checks(response):
    """Gives one response stream_check_policy() (Django's CSP middleware reads `_csp_config`, as csp_override sets)."""
    response._csp_config = stream_check_policy()
    return response


class StreamCheckPolicyMixin:
    """For a class-based view whose page renders a StreamUrlField: its responses carry stream_check_policy()."""

    def dispatch(self, request, *args, **kwargs):
        return allow_stream_checks(super().dispatch(request, *args, **kwargs))
