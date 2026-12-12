"""Rights and licences: what lets a station carry what it broadcasts, as a list of choices (the user: "a list of
options, for each one, and then an option others"):

- a licence from each Romanian collective management body a radio needs (ORDA's radio broadcasting methodologies:
  UCMR-ADA for the music's authors, CREDIDAM for its performers, UPFR for the recordings' producers), each with its
  licence or contract number;
- "Difuzăm doar conținut propriu", which leaves the others out;
- "Altele", with its text.

It is kept as text (StationOwner.rights_info, AgreementAnswer.rights_info: the evidence, which staff, the emails and
"Evidence for the App Store" read), one line per choice, in Romanian whatever the page's language, so that it reads
back into the choices (`read`); an older free text reads back as "Altele" with that text. No migration.

    rights_info = RightsField(label=_('Rights and licences'))   # cleans to that text
"""
from dataclasses import dataclass, field

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _, pgettext_lazy

from .media import WIDGET_MEDIA

# key, the body's name (also its line in the text), what it covers
LICENCES = (
    ('ucmr_ada', 'UCMR-ADA', _("The music's authors: composers and lyricists")),
    ('credidam', 'CREDIDAM', _('The performers: singers and musicians')),
    ('upfr', 'UPFR', _("The recordings' producers")),
)
OWN_CONTENT = 'own_content'
OTHER = 'other'
KEYS = (*(key for key, _name, _covers in LICENCES), OWN_CONTENT, OTHER)
# The text's lines for the two choices that aren't licences (stored: never translated).
OWN_CONTENT_LINE = 'Difuzăm doar conținut propriu'
OTHER_LINE = 'Altele:'
NUMBER_MAX = 80
OTHER_MAX = 500


@dataclass
class Rights:
    ticked: tuple = ()
    numbers: dict = field(default_factory=dict)
    other: str = ''


def read(text: str) -> Rights:
    """The choices a text holds: our lines, and anything else as "Altele"."""
    names = {name: key for key, name, _covers in LICENCES}
    ticked, numbers, other = [], {}, []
    for line in (text or '').splitlines():
        line = line.strip()
        name, colon, number = line.partition(':')
        if name.strip() in names and (colon or line == name):
            key = names[name.strip()]
            ticked.append(key)
            numbers[key] = number.strip()
        elif line == OWN_CONTENT_LINE:
            ticked.append(OWN_CONTENT)
        elif line.startswith(OTHER_LINE):
            other.append(line[len(OTHER_LINE):].strip())
        elif line:
            other.append(line)
    if any(other):
        ticked.append(OTHER)
    return Rights(tuple(key for key in KEYS if key in ticked), numbers, '\n'.join(filter(None, other)))


def write(rights: Rights) -> str:
    """The text of the choices, one line each, in the list's order."""
    lines = []
    for key, name, _covers in LICENCES:
        if key in rights.ticked:
            number = rights.numbers.get(key, '')
            lines.append(f'{name}: {number}' if number else name)
    if OWN_CONTENT in rights.ticked:
        lines.append(OWN_CONTENT_LINE)
    if OTHER in rights.ticked:
        lines.append(f'{OTHER_LINE} {rights.other}')
    return '\n'.join(lines)


def _plain(value) -> str:
    return ' '.join(str(value or '').split())


class RightsInput(forms.Widget):
    """A box per choice; a ticked licence shows its number's input, "Altele" its text (rcRights in widgets.js; without
    the script they all show). Its inputs: `<name>` (the boxes), `<name>-<licence>`, `<name>-other`."""

    template_name = 'radio_crestin/widgets/rights.html'
    media = WIDGET_MEDIA
    use_fieldset = True

    def __init__(self, attrs=None):
        super().__init__({'class': 'el-input', **(attrs or {})})

    def value_from_datadict(self, data, files, name):
        ticked = data.getlist(name) if hasattr(data, 'getlist') else data.get(name) or []
        return Rights(tuple(key for key in KEYS if key in ticked),
                      {key: _plain(data.get(f'{name}-{key}')) for key, _name, _covers in LICENCES},
                      str(data.get(f'{name}-{OTHER}') or '').strip())

    def value_omitted_from_data(self, data, files, name):
        return False  # no box ticked sends nothing: that is an answer too

    def format_value(self, value):
        return value if isinstance(value, Rights) else read(value)

    def id_for_label(self, id_):
        return f'{id_}_0' if id_ else id_

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        rights = context['widget']['value']
        own_id = context['widget']['attrs'].get('id') or f'id_{name}'
        options = [{'value': key, 'label': label, 'covers': covers, 'number_name': f'{name}-{key}',
                    'number': rights.numbers.get(key, ''),
                    'number_label': _('%(body)s licence or contract number') % {'body': label}}
                   for key, label, covers in LICENCES]
        options += [
            {'value': OWN_CONTENT, 'label': _('We broadcast only our own content'),
             'covers': _('We hold the rights to everything we broadcast: no licence needed.')},
            {'value': OTHER, 'label': pgettext_lazy('rights', 'Other')},
        ]
        for index, option in enumerate(options):
            option.update(id=f'{own_id}_{index}', ticked=option['value'] in rights.ticked)
        context['widget'].update(options=options, other_name=f'{name}-{OTHER}', other=rights.other,
                                 number_max=NUMBER_MAX, other_max=OTHER_MAX)
        return context


class RightsField(forms.Field):
    """The choices, checked: at least one (when required), "Altele" with its text, and "conținut propriu" alone.
    Cleans to their text (`write`)."""

    widget = RightsInput
    default_error_messages = {
        'required': _('Choose at least one option.'),
        'other': _('Write which other rights or licences.'),
        'own_content': _('“We broadcast only our own content” leaves the licences out: untick one or the other.'),
        'too_long': _('Write at most %(limit_value)d characters.'),
    }

    def to_python(self, value):
        return value if isinstance(value, Rights) else read(value)

    def validate(self, value):
        if not value.ticked:
            if self.required:
                raise ValidationError(self.error_messages['required'], code='required')
            return
        if OWN_CONTENT in value.ticked and len(value.ticked) > 1:
            raise ValidationError(self.error_messages['own_content'], code='own_content')
        if OTHER in value.ticked and not value.other:
            raise ValidationError(self.error_messages['other'], code='other')
        for text, limit in ((value.other, OTHER_MAX), *((number, NUMBER_MAX) for number in value.numbers.values())):
            if len(text) > limit:
                raise ValidationError(self.error_messages['too_long'], code='too_long', params={'limit_value': limit})

    def clean(self, value):
        rights = self.to_python(value)
        self.validate(rights)
        return write(rights)

    def has_changed(self, initial, data):
        return write(self.to_python(initial)) != write(self.to_python(data))
