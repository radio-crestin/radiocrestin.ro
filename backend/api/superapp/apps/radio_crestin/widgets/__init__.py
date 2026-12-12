"""Form fields for what station owners and producers edit: the logo, the stream address and WhatsApp. They are the
website's update form's rich inputs (web/src/common/components/Agreement/) as Django fields, for the partner portal
and the staff admin. Their words are English in the code, Romanian in the admin (docs/admin-romanian.md); each
works without JavaScript as a plain input.

    from superapp.apps.radio_crestin.widgets import LogoField, StreamUrlField, WhatsAppField

    class StationForm(forms.Form):
        logo = LogoField(label=_("Station's logo"), required=False)        # kind='producer': an artist's picture
        stream_url = StreamUrlField(label=_('Live stream address'))
        phone = forms.CharField(label=_('Phone'), required=False)
        whatsapp = WhatsAppField(label=_('WhatsApp'), phone_field='phone')

        def __init__(self, *args, station, pending_logo_url='', **kwargs):
            super().__init__(*args, **kwargs)
            self.fields['logo'].widget.show(subject=station.title, current_url=station.thumbnail_url or '',
                                            pending_url=pending_logo_url)

- LogoField: the logo's row (its picture, what will happen to it, "Schimbați sigla") and an editor in a dialog that
  frames the chosen picture (move, zoom, turn, a transparent, white or black background) and posts it as a
  1024 × 1024 PNG. `cleaned_data['logo']` is a ContentFile (agreement_artwork.clean_upload decoded it and saved it
  again: a square PNG, at most 1024 px), None (nothing sent) or False (the person dropped the logo waiting for
  review, `pending_url`). `show()` takes the URLs to draw. A click on the picture frames it again when the canvas may
  read it: a path of this site, or `current_source` / `pending_source` (a copy from this site, or sent with CORS);
  else the click chooses a file (the stations' logos on the public bucket come without CORS headers). The form needs
  `enctype="multipart/form-data"`. A form returned with errors loses the chosen file (browsers can't refill a file
  input): keep the cleaned logo yourself if that matters.
- StreamUrlField: the address with a play button; 3 s after the typing stops the browser checks it plays (muted, 10 s
  at most) and says so under it. Cleans with the update page's rules (services/agreements.py): at most 500
  characters, http or https, https:// added when typed without.
- RightsField: rights and licences as a box per choice (UCMR-ADA, CREDIDAM, UPFR with their numbers, "conținut
  propriu", "Altele" with its text), cleaned to the text kept as evidence (rights.py says how).
- WhatsAppField: the number and "Același număr ca la telefon"; ticked, it cleans to `phone_field`'s value (the
  phone field of the same form). The update page's phone rules.

Render a field with the theme's field template (label, "Optional", the error): `{% include
"components/inputs/field.html" with field=form.logo %}`, or `{{ form.logo }}` in your own markup.

Scripts: `{{ form.media }}` (static/radio_crestin/widgets/widgets.js and .css) must be in the page's HTML before
Alpine starts, e.g. in `{% block extrahead %}`, and the page loaded whole: a UIPage with `boost_safe = False`, since
scripts in HTML that htmx swaps in never run. A form that only ever arrives in a drawer or dialog needs the script on
every page instead (UNFOLD["SCRIPTS"]). A page with a StreamUrlField answers with stream_check_policy()
(StreamCheckPolicyMixin on its view, or allow_stream_checks(response)): the site's policy plus https fetches and blob:
media for hls.js, on that page only. The editor needs nothing more (its previews are data: URLs).
"""
from .logo import LogoField, LogoInput
from .rights import RightsField, RightsInput
from .stream import StreamCheckPolicyMixin, StreamUrlField, StreamUrlInput, allow_stream_checks, stream_check_policy
from .whatsapp import SameAsPhone, WhatsAppField, WhatsAppInput

__all__ = [
    'LogoField', 'LogoInput', 'RightsField', 'RightsInput', 'SameAsPhone', 'StreamCheckPolicyMixin', 'StreamUrlField', 'StreamUrlInput', 'WhatsAppField',
    'WhatsAppInput', 'allow_stream_checks', 'stream_check_policy',
]
